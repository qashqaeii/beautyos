"""Batch manifest stored in the existing audit log; no schema changes.

Cleanup is deliberately refused after any operational record changes. The QA
database must be disposable and offline while seeding or cleaning.
"""
import hashlib
import json
from django.apps import apps
from django.core import serializers
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models.deletion import Collector
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.salons.models import Salon, SalonMembership, SalonSettings

MARK = "qa-owner-salon-v1"
ENTITY = "owner_qa_batch"
CONFIG = {"salons.salonsettings", "retention.automationpolicy", "loyalty.loyaltypolicy"}
# Existing onboarding/catalog data may be kept, but never modified or deleted.
BASELINE = CONFIG | {"salons.salonmembership", "salons.salonworkhours", "staff.staffprofile",
    "staff.staffworkhours", "services.servicecategory", "services.service",
    "customers.customertag", "audit.auditlog"}


def scoped_models():
    for model in apps.get_models():
        if model._meta.proxy:
            continue
        try:
            field = model._meta.get_field("salon")
        except Exception:
            continue
        if field.concrete and field.is_relation and field.related_model is Salon:
            yield model


def rows(model, salon):
    return model._base_manager.filter(salon_id=salon.pk).order_by("pk")


def fingerprint(qs):
    raw = serializers.serialize("json", qs)
    return hashlib.sha256(raw.encode()).hexdigest()


def assert_empty_operational(salon):
    # Limit this check to the salon's business apps, not platform billing.
    for model in scoped_models():
        label = model._meta.label_lower
        if model._meta.app_label in {"platform_admin", "website"} or label in BASELINE:
            continue
        if rows(model, salon).exists():
            raise CommandError("Existing operational data: " + label)


def capture_before(salon):
    before = {}
    for model in scoped_models():
        label = model._meta.label_lower
        qs = rows(model, salon)
        before[label] = {"ids": [str(pk) for pk in qs.values_list("pk", flat=True)]}
        if label in CONFIG:
            before[label]["config"] = json.loads(serializers.serialize("json", qs))
    before["_booking"] = salon.is_accepting_bookings
    return before


def record_batch(salon, owner, before):
    created = {}
    for model in scoped_models():
        label = model._meta.label_lower
        qs = rows(model, salon).exclude(pk__in=before[label]["ids"])
        ids = [str(pk) for pk in qs.values_list("pk", flat=True)]
        if ids:
            created[label] = {"ids": ids, "hash": fingerprint(qs)}
    users = User.objects.filter(salon_memberships__salon=salon, salon_memberships__staff_profile__bio=MARK).distinct().order_by("pk")
    manifest = {"created": created, "users": [str(pk) for pk in users.values_list("pk", flat=True)],
                "user_hash": fingerprint(users), "before": before,
                "config_hashes": {label: fingerprint(rows(apps.get_model(label), salon)) for label in CONFIG}}
    return AuditLog.objects.create(salon=salon, actor=owner, action="create", entity_type=ENTITY,
        entity_id=MARK, message="QA batch manifest", metadata=manifest)


@transaction.atomic
def cleanup(salon, dry_run=False):
    salon = Salon.objects.select_for_update().get(pk=salon.pk)
    batches = list(AuditLog.objects.filter(salon=salon, entity_type=ENTITY, entity_id=MARK))
    if len(batches) != 1:
        raise CommandError("Exactly one QA manifest required; legacy batches cannot be safely deleted.")
    batch = batches[0]
    manifest = batch.metadata
    created = manifest["created"]
    before = manifest["before"]
    allowed = {}
    for label, spec in created.items():
        model = apps.get_model(label)
        qs = rows(model, salon).filter(pk__in=spec["ids"])
        if fingerprint(qs) != spec["hash"]:
            raise CommandError("QA records changed; restore an offline backup instead: " + label)
        allowed[model] = set(spec["ids"])
    for label, expected in manifest["config_hashes"].items():
        if fingerprint(rows(apps.get_model(label), salon)) != expected:
            raise CommandError("QA configuration changed: " + label)
    if salon.is_accepting_bookings:
        raise CommandError("Booking settings changed since QA seed.")
    users = User.objects.filter(pk__in=manifest["users"]).order_by("pk")
    if fingerprint(users) != manifest["user_hash"] or users.filter(is_active=True).exists():
        raise CommandError("QA users changed.")
    if SalonMembership.objects.filter(user__in=users).exclude(salon=salon).exists():
        raise CommandError("QA user is linked to another salon.")
    # Refuse any newly added operational record, even if it does not reference
    # a seeded row. Baseline records and the manifest itself are never deleted.
    for model in scoped_models():
        label = model._meta.label_lower
        if label not in before:
            raise CommandError("Schema changed; use offline backup.")
        expected = set(before[label]["ids"]) | allowed.get(model, set())
        if model is AuditLog:
            expected.add(str(batch.pk))
        actual = set(str(pk) for pk in rows(model, salon).values_list("pk", flat=True))
        if actual != expected:
            raise CommandError("Salon data changed: " + label)
    if dry_run:
        return sum(len(v) for v in allowed.values()) + len(manifest["users"])
    # Delete leaf models first. Before every delete, inspect Django's collector
    # to reject cascades outside the exact manifest, including other tenants.
    pending = dict(allowed)
    while pending:
        progress = False
        for model, ids in list(pending.items()):
            qs = rows(model, salon).filter(pk__in=ids)
            collector = Collector(using=qs.db)
            try:
                collector.collect(qs)
            except Exception:
                continue
            # Explicitly reject implicit updates and cascading business rows.
            if any(q.exists() if hasattr(q, "exists") else bool(q) for groups in collector.field_updates.values() for q in groups):
                continue
            safe = all(str(obj.pk) in allowed.get(m, set())
                       for m, objs in collector.data.items() for obj in objs)
            for fast in collector.fast_deletes:
                m = fast.model
                if m._meta.auto_created:
                    # M2M rows can also attach an unrelated object; the
                    # fingerprint above includes the owning object's M2M links.
                    continue
                safe = safe and all(str(pk) in allowed.get(m, set()) for pk in fast.values_list("pk", flat=True))
            if not safe:
                continue
            collector.delete()
            del pending[model]
            progress = True
        if not progress:
            raise CommandError("Unsafe or protected dependencies; cleanup rolled back. Restore an offline backup.")
    # Users must have no remaining links; collector checks the same invariant.
    collector = Collector(using=users.db)
    collector.collect(users)
    if any(q.exists() if hasattr(q, "exists") else bool(q) for groups in collector.field_updates.values() for q in groups) or any(m is not User for m in collector.data):
        raise CommandError("QA users have dependencies; cleanup rolled back.")
    if any(not q.model._meta.auto_created and q.exists() for q in collector.fast_deletes):
        raise CommandError("QA users have dependent records; cleanup rolled back.")
    collector.delete()
    for label in CONFIG:
        for obj in serializers.deserialize("json", json.dumps(before[label]["config"])):
            if not type(obj.object)._base_manager.filter(pk=obj.object.pk, salon_id=salon.pk).exists():
                raise CommandError("Baseline configuration missing.")
            obj.save()
    salon.is_accepting_bookings = before["_booking"]
    salon.save(update_fields=["is_accepting_bookings", "updated_at"])
    batch.delete()
    return sum(len(v) for v in allowed.values()) + len(manifest["users"])
