"""Convert inactive synthetic staff to local-only standard OTP accounts."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.accounts.models import User
from apps.accounts.qa_login import enabled, MARK
from apps.audit.models import AuditLog
from apps.core.demo_seed.owner_batch import fingerprint
from apps.core.utils.phone import normalize_iran_mobile
from apps.salons.models import SalonMembership, SalonSettings
from apps.retention.models import AutomationPolicy

class Command(BaseCommand):
    help = "Repair seeded staff login phones in the owner's local QA salon."

    def add_arguments(self, parser):
        parser.add_argument("--phone", required=True)
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **opts):
        if not enabled():
            raise CommandError("Local SQLite with DevSMSProvider only.")
        owners = list(SalonMembership.objects.filter(user__phone=normalize_iran_mobile(opts["phone"]), role="owner", is_active=True, salon__is_active=True).select_related("salon"))
        if len(owners) != 1:
            raise CommandError("Exactly one active owned salon required.")
        salon = owners[0].salon
        batch = AuditLog.objects.select_for_update().filter(salon=salon, entity_type="owner_qa_batch", entity_id=MARK).first()
        if not batch:
            raise CommandError("No owner QA batch found.")
        cfg = SalonSettings.objects.get(salon=salon)
        if cfg.sms_transactional_enabled or cfg.sms_marketing_enabled or salon.is_accepting_bookings:
            raise CommandError("Disable public bookings and SMS before repairing QA accounts.")
        ids = batch.metadata["users"]
        users = User.objects.select_for_update().filter(pk__in=ids).order_by("pk")
        if users.count() != 13:
            raise CommandError("Expected 13 generated staff accounts.")
        planned = []
        for user in users:
            membership = user.salon_memberships.filter(salon=salon, is_active=True, role__in=("specialist","receptionist"), staff_profile__bio=MARK).first()
            if not membership or user.salon_memberships.count()!=1 or user.is_staff or user.is_superuser or user.has_usable_password():
                raise CommandError("Unexpected QA identity; no changes made.")
            prefix = "QA" + salon.pk.hex[:10]
            if user.phone.startswith(prefix):
                suffix = user.phone[len(prefix):]
            elif user.phone.startswith("+98912000"):
                suffix = user.phone[-4:]
            else:
                raise CommandError("Unexpected QA phone; no changes made.")
            if suffix not in {str(i) for i in range(8000,8013)}:
                raise CommandError("Unexpected QA phone index.")
            target = normalize_iran_mobile("0912000"+suffix)
            if User.objects.exclude(pk=user.pk).filter(phone=target).exists():
                raise CommandError("Phone collision; no changes made.")
            planned.append((user,target))
        if len({target for _,target in planned}) != 13:
            raise CommandError("Duplicate phone mapping.")
        unchanged = fingerprint(users) == batch.metadata["user_hash"]
        for user,target in planned:
            self.stdout.write(f"{user.full_name}: 0{target[3:]}")
            if not opts["dry_run"] and (user.phone != target or not user.is_active):
                user.phone=target
                user.is_active=True
                user.save(update_fields=["phone","is_active","updated_at"])
        if not opts["dry_run"] and unchanged:
            batch.metadata["user_hash"] = fingerprint(User.objects.filter(pk__in=ids).order_by("pk"))
            batch.save(update_fields=["metadata","updated_at"])
        self.stdout.write("Dry run: no writes." if opts["dry_run"] else "QA staff phones repaired. Use local OTP login.")
