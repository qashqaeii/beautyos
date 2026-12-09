import os
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from apps.core.utils.phone import normalize_iran_mobile
from apps.core.demo_seed.owner_batch import cleanup
from apps.salons.models import SalonMembership

class Command(BaseCommand):
    help = "Remove an unchanged owner QA batch on an offline local SQLite database."

    def add_arguments(self, parser):
        parser.add_argument("--phone", required=True)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--confirm", action="store_true")

    def handle(self, *args, **opts):
        if (getattr(settings, "ALLOW_DEMO_SEED", False) is not True
                or not os.environ.get("DJANGO_SETTINGS_MODULE", "").endswith(".local")
                or connection.vendor != "sqlite"
                or getattr(settings, "BEAUTYOS_AUTOMATION_SEND_ENABLED", False)
                or settings.BEAUTYOS_SMS_PROVIDER != "apps.accounts.sms.DevSMSProvider"):
            raise CommandError("Local offline SQLite QA only.")
        if not opts["dry_run"] and not opts["confirm"]:
            raise CommandError("Use --dry-run first, then --confirm.")
        try:
            phone = normalize_iran_mobile(opts["phone"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        matches = list(SalonMembership.objects.filter(user__phone=phone, role="owner", is_active=True, salon__is_active=True).select_related("salon"))
        if len(matches) != 1:
            raise CommandError("Exactly one active owned salon required.")
        count = cleanup(matches[0].salon, dry_run=opts["dry_run"])
        self.stdout.write(f"{'Planned' if opts['dry_run'] else 'Removed'}: {count} QA records (including users).")
