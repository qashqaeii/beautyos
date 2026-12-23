"""Consent-based guest collaboration and private workplace operations."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.salons.models import Salon, SalonMembership
from apps.core.utils.phone import normalize_iran_mobile
from apps.salons.permissions_policy import P_MEMBERS_MANAGE, has_permission
from apps.staff.models import GuestProvider, SpecialistGuestLink, SpecialistLocation


def _require_actor(actor):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied


def _require_manager(actor, salon):
    _require_actor(actor)
    member = SalonMembership.objects.filter(user=actor, salon=salon, is_active=True).first()
    if not has_permission(member, P_MEMBERS_MANAGE):
        raise PermissionDenied


@transaction.atomic
def invite_guest_identity(*, actor, salon, guest_id, specialist):
    """A salon owner proposes a link; the authenticated specialist must accept."""
    _require_manager(actor, salon)
    if not specialist.is_active:
        raise ValidationError("حساب متخصص فعال نیست.")
    specialist = get_user_model().objects.select_for_update().get(pk=specialist.pk)
    if not specialist.is_active:
        raise ValidationError("حساب متخصص فعال نیست.")
    Salon.objects.select_for_update().get(pk=salon.pk)
    _require_manager(actor, salon)
    guest = GuestProvider.scoped(salon).select_for_update().filter(pk=guest_id, is_active=True).first()
    if guest is None:
        raise PermissionDenied
    link = SpecialistGuestLink.objects.filter(guest=guest).first()
    if link is not None:
        if link.user_id != specialist.pk or link.revoked_at:
            raise ValidationError("این همکاری نیازمند بررسی مجدد است.")
        return link
    return SpecialistGuestLink.objects.create(
        guest=guest, user=specialist, salon_accepted_at=timezone.now(),
    )


def _require_guest_registry_owner(actor, salon):
    from apps.salons.entitlements import entitlements_for
    _require_manager(actor, salon)
    if not SalonMembership.objects.filter(
        user=actor, salon=salon, role=SalonMembership.Role.OWNER, is_active=True,
    ).exists() or not entitlements_for(salon).is_solo:
        raise PermissionDenied


def _audit_guest_link(*, actor, salon, link, event):
    from apps.audit.models import AuditLog
    AuditLog.objects.create(
        salon=salon, actor=actor, action=AuditLog.Action.UPDATE,
        entity_type="specialist_guest_link", entity_id=str(link.pk),
        message="تغییر وضعیت دعوت همکاری مهمان", metadata={"event": event},
    )


@transaction.atomic
def invite_registered_guest(*, actor, salon, guest_id, phone=""):
    """Explicit owner action; never automatically link a matching mobile number."""
    _require_guest_registry_owner(actor, salon)
    guest = GuestProvider.scoped(salon).filter(pk=guest_id, is_active=True).first()
    if guest is None:
        raise PermissionDenied
    original_phone = guest.phone
    try:
        normalized = normalize_iran_mobile(original_phone or phone)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    specialist = get_user_model().objects.select_for_update().filter(
        phone=normalized, is_active=True,
    ).first()
    if specialist is None or specialist.pk == actor.pk:
        raise ValidationError("ارسال دعوت ممکن نیست؛ شماره حساب فعال متخصص را بررسی کنید.")
    Salon.objects.select_for_update().get(pk=salon.pk)
    _require_guest_registry_owner(actor, salon)
    guest = GuestProvider.scoped(salon).select_for_update().filter(pk=guest_id, is_active=True).first()
    if guest is None:
        raise PermissionDenied
    if guest.phone != original_phone:
        raise ValidationError("شماره همکار تغییر کرده است؛ دوباره تلاش کنید.")
    existing = SpecialistGuestLink.objects.filter(guest=guest).first()
    link = invite_guest_identity(actor=actor, salon=salon, guest_id=guest.pk, specialist=specialist)
    if not guest.phone:
        guest.phone = normalized
        guest.save(update_fields=["phone", "updated_at"])
    if existing is None:
        _audit_guest_link(actor=actor, salon=salon, link=link, event="invited")
    return link


def guard_future_guest_bookings(guest_id):
    from apps.appointments.models import Appointment

    if Appointment.objects.filter(
        staff__guest_id=guest_id, end_at__gt=timezone.now(),
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    ).exists():
        raise ValidationError("برای این همکاری نوبت فعال آینده وجود دارد؛ ابتدا نوبت‌ها را تعیین تکلیف کنید.")


@transaction.atomic
def revoke_guest_identity_by_salon(*, actor, salon, guest_id, pending_only=False):
    """Withdraw a pending invitation or end an accepted link, without erasing history."""
    _require_guest_registry_owner(actor, salon)
    candidate = SpecialistGuestLink.objects.filter(
        guest_id=guest_id, guest__salon=salon, revoked_at__isnull=True,
        salon_accepted_at__isnull=False,
    ).values("pk", "user_id").first()
    if candidate is None:
        raise PermissionDenied
    get_user_model().objects.select_for_update().get(pk=candidate["user_id"])
    Salon.objects.select_for_update().get(pk=salon.pk)
    _require_guest_registry_owner(actor, salon)
    link = SpecialistGuestLink.objects.select_for_update().filter(
        pk=candidate["pk"], user_id=candidate["user_id"], guest__salon=salon,
        revoked_at__isnull=True, salon_accepted_at__isnull=False,
    ).first()
    if link is None:
        raise PermissionDenied
    if pending_only != (link.specialist_accepted_at is None):
        raise ValidationError("وضعیت همکاری تغییر کرده است؛ صفحه را به‌روزرسانی کنید.")
    guard_future_guest_bookings(link.guest_id)
    link.revoked_at = timezone.now()
    link.save(update_fields=["revoked_at", "updated_at"])
    _audit_guest_link(actor=actor, salon=salon, link=link, event="withdrawn" if pending_only else "ended_by_salon")
    return link


@transaction.atomic
def accept_guest_identity(*, actor, link_id):
    _require_actor(actor)
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    # Keep identity changes serialized with legacy guest bookings too.
    candidate = SpecialistGuestLink.objects.filter(
        pk=link_id, user=actor, revoked_at__isnull=True,
        salon_accepted_at__isnull=False,
    ).values("guest__salon_id").first()
    if candidate is None:
        raise PermissionDenied
    Salon.objects.select_for_update().get(pk=candidate["guest__salon_id"])
    link = SpecialistGuestLink.objects.select_for_update().filter(
        pk=link_id, user=actor, revoked_at__isnull=True,
        salon_accepted_at__isnull=False,
    ).first()
    if link is None:
        raise PermissionDenied
    if not GuestProvider.objects.filter(pk=link.guest_id, is_active=True, salon__is_active=True).exists():
        raise ValidationError("همکاری دیگر فعال نیست.")
    if not link.specialist_accepted_at:
        link.specialist_accepted_at = timezone.now()
        link.save(update_fields=["specialist_accepted_at", "updated_at"])
        # Linking an existing guest imports their outstanding appointments
        # into the global calendar. Reject a conflict atomically instead of
        # silently accepting two simultaneous commitments.
        from apps.appointments.models import Appointment
        from apps.appointments.services.scheduling import has_overlap
        existing = Appointment.objects.filter(
            staff__guest_id=link.guest_id,
            end_at__gt=timezone.now(),
            status__in=[
                Appointment.Status.PENDING, Appointment.Status.CONFIRMED,
                Appointment.Status.CHECKED_IN,
            ],
        )
        salon = Salon.objects.get(pk=candidate["guest__salon_id"])
        for appointment in existing.iterator():
            if has_overlap(
                salon, appointment.staff_id, appointment.start_at,
                appointment.end_at, exclude_id=appointment.pk,
            ):
                raise ValidationError("نوبت‌های قبلی این همکاری با برنامه متخصص تداخل دارد؛ ابتدا آن‌ها را تعیین تکلیف کنید.")
    return link



@transaction.atomic
def decline_guest_identity(*, actor, link_id):
    """Decline an unaccepted invitation without changing active collaborations."""
    _require_actor(actor)
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    link = SpecialistGuestLink.objects.select_for_update().filter(
        pk=link_id, user=actor, revoked_at__isnull=True,
        salon_accepted_at__isnull=False, specialist_accepted_at__isnull=True,
    ).first()
    if link is None:
        raise PermissionDenied
    link.revoked_at = timezone.now()
    link.save(update_fields=["revoked_at", "updated_at"])
    return link



@transaction.atomic
def end_guest_identity(*, actor, link_id):
    """End an accepted collaboration only when no future active bookings remain."""

    _require_actor(actor)
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    # Resolve the salon first, then lock in the same user -> salon -> link
    # order used by guest appointment creation.
    candidate = SpecialistGuestLink.objects.filter(
        pk=link_id, user=actor, revoked_at__isnull=True,
        salon_accepted_at__isnull=False, specialist_accepted_at__isnull=False,
    ).values("guest__salon_id").first()
    if candidate is None:
        raise PermissionDenied
    Salon.objects.select_for_update().get(pk=candidate["guest__salon_id"])
    link = SpecialistGuestLink.objects.select_for_update().filter(
        pk=link_id, user=actor, revoked_at__isnull=True,
        salon_accepted_at__isnull=False, specialist_accepted_at__isnull=False,
    ).first()
    if link is None:
        raise PermissionDenied
    guard_future_guest_bookings(link.guest_id)
    link.revoked_at = timezone.now()
    link.save(update_fields=["revoked_at", "updated_at"])
    return link


def personal_locations(*, actor):
    _require_actor(actor)
    return SpecialistLocation.objects.filter(user=actor)


@transaction.atomic
def save_personal_location(*, actor, name, kind, address="", travel_minutes=0, location_id=None):
    _require_actor(actor)
    if not isinstance(name, str) or not name.strip():
        raise ValidationError("نام محل فعالیت الزامی است.")
    if not isinstance(travel_minutes, int) or not 0 <= travel_minutes <= 1440:
        raise ValidationError("زمان رفت‌وآمد باید بین صفر تا ۱۴۴۰ دقیقه باشد.")
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    if location_id is None:
        location = SpecialistLocation(user=actor)
    else:
        location = personal_locations(actor=actor).select_for_update().filter(pk=location_id).first()
        if location is None:
            raise PermissionDenied
    location.name = name.strip()
    location.kind = kind
    location.address = address
    location.travel_minutes = travel_minutes
    location.full_clean()
    location.save()
    return location


@transaction.atomic
def deactivate_personal_location(*, actor, location_id):
    _require_actor(actor)
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    location = personal_locations(actor=actor).select_for_update().filter(pk=location_id).first()
    if location is None:
        raise PermissionDenied
    location.is_active = False
    location.save(update_fields=["is_active", "updated_at"])
