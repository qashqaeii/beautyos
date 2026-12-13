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
