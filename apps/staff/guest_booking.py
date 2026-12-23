"""Provider identity and dated availability primitives.

Guest booking is deliberately not published until settlement and calendar gates
are complete. Preparing a profile never creates a login or exposes public slots.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from apps.salons.models import Salon
from apps.staff.models import GuestProvider, GuestVisit, StaffProfile


@transaction.atomic
def prepare_guest_profile(*, salon, guest_id):
    Salon.objects.select_for_update().get(pk=salon.pk)
    guest = GuestProvider.scoped(salon).select_for_update().filter(pk=guest_id, is_active=True).first()
    if not guest:
        raise ValidationError("همکار مهمان معتبر نیست.")
    profile, _ = StaffProfile.objects.get_or_create(guest=guest, defaults={
        "salon": salon, "display_name": guest.name, "title": guest.specialty,
        "is_active": True, "is_bookable": False,
    })
    if profile.salon_id != salon.pk or profile.membership_id:
        raise ValidationError("هویت ارائه‌دهنده معتبر نیست.")
    profile.services.set(guest.services.filter(salon=salon, is_active=True, is_deleted=False))
    return profile


def confirmed_guest_visit(*, salon, profile, start, end):
    """Find one exact dated presence covering the entire service."""
    if profile.salon_id != salon.pk or not profile.guest_id or profile.membership_id:
        raise ValidationError("همکار مهمان معتبر نیست.")
    if not profile.is_active or profile.is_deleted or not GuestProvider.scoped(salon).filter(pk=profile.guest_id, is_active=True).exists():
        raise ValidationError("همکار مهمان فعال نیست.")
    if timezone.is_naive(start) or timezone.is_naive(end):
        raise ValidationError("زمان رزرو باید دارای منطقه زمانی باشد.")
    first, last = timezone.localtime(start), timezone.localtime(end)
    if first < timezone.localtime() or last <= first or first.date() != last.date():
        raise ValidationError("بازه رزرو معتبر نیست.")
    visits = GuestVisit.scoped(salon).filter(guest_id=profile.guest_id, cancelled=False,
        day=first.date(), start_time__lte=first.time(), end_time__gte=last.time())
    rows = list(visits[:2])
    if len(rows) != 1:
        raise ValidationError("تمام مدت خدمت باید در یک حضور تأییدشده مهمان قرار گیرد.")
    return rows[0]


def guest_booking_enabled():
    """Release gate: requires explicit operator opt-in after calendar/finance QA."""
    from django.conf import settings
    return getattr(settings, "BEAUTYOS_GUEST_BOOKING_ENABLED", False)


def solo_booking_profiles(salon, membership):
    from django.db.models import Q
    from apps.salons.models import SalonMembership
    from apps.salons.entitlements import entitlements_for
    if not membership or not membership.is_active or membership.salon_id != salon.pk or membership.role != SalonMembership.Role.OWNER or not entitlements_for(salon).is_solo:
        return StaffProfile.objects.none()
    allowed = Q(membership=membership)
    if guest_booking_enabled():
        allowed |= Q(guest__salon=salon, guest__is_active=True) & (
            Q(guest__specialist_link__isnull=True) |
            Q(
                guest__specialist_link__salon_accepted_at__isnull=False,
                guest__specialist_link__specialist_accepted_at__isnull=False,
                guest__specialist_link__revoked_at__isnull=True,
            )
        )
    return StaffProfile.scoped(salon).filter(allowed, is_active=True, is_deleted=False).filter(
        Q(membership=membership, is_bookable=True) | Q(guest__isnull=False)).distinct()


def validate_guest_booking(*, salon, profile, service, start, end, actor, source):
    from apps.appointments.models import Appointment
    from apps.salons.models import SalonMembership, SalonWorkHours
    from apps.salons.entitlements import entitlements_for
    if not guest_booking_enabled() or source != Appointment.Source.INTERNAL or not entitlements_for(salon).is_solo:
        raise ValidationError("رزرو مهمان هنوز فعال نیست.")
    if not SalonMembership.objects.filter(salon=salon, user=actor, role=SalonMembership.Role.OWNER, is_active=True).exists():
        raise ValidationError("فقط مالک می‌تواند برای مهمان نوبت ثبت کند.")
    # A revoked or unaccepted identity cannot receive new bookings.
    # Unlinked legacy guest providers retain their existing booking workflow.
    from apps.staff.models import SpecialistGuestLink
    if SpecialistGuestLink.objects.filter(guest_id=profile.guest_id).exists():
        if not SpecialistGuestLink.objects.filter(
            guest_id=profile.guest_id,
            revoked_at__isnull=True,
            salon_accepted_at__isnull=False,
            specialist_accepted_at__isnull=False,
        ).exists():
            raise ValidationError("همکاری متخصص تأیید نشده یا پایان یافته است.")
    visit = confirmed_guest_visit(salon=salon, profile=profile, start=start, end=end)
    if service.salon_id != salon.pk or not profile.guest.services.filter(pk=service.pk, salon=salon, is_active=True, is_deleted=False).exists():
        raise ValidationError("مهمان این خدمت را ارائه نمی‌دهد.")
    first, last = timezone.localtime(start), timezone.localtime(end)
    hours = SalonWorkHours.objects.filter(salon=salon)
    opening = hours.filter(weekday=(first.date().weekday()+2)%7).first()
    if (opening is None and hours.exists()) or (opening and (opening.is_closed or first.time()<opening.start_time or last.time()>opening.end_time)):
        raise ValidationError("خارج از ساعات فعالیت کسب‌وکار است.")
    return visit
