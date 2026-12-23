from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from apps.staff.busy_time import create_busy_time
from apps.staff.travel import personal_busy_intervals
from apps.staff.models import SpecialistCustomer, SpecialistService, SpecialistLocation, SpecialistPersonalAppointment


def _lock(actor):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied
    get_user_model().objects.select_for_update().get(pk=actor.pk)


@transaction.atomic
def book(*, actor, customer_id, service_id, location_id, start):
    _lock(actor)
    customer = SpecialistCustomer.objects.select_for_update().filter(user=actor, pk=customer_id, is_active=True).first()
    service = SpecialistService.objects.select_for_update().filter(user=actor, pk=service_id, is_active=True).first()
    location = SpecialistLocation.objects.select_for_update().filter(user=actor, pk=location_id, is_active=True).first()
    if not all((customer, service, location)):
        raise PermissionDenied
    if timezone.is_naive(start) or service.duration_minutes <= 0:
        raise ValidationError("زمان نوبت معتبر نیست.")
    end = start + timedelta(minutes=service.duration_minutes)
    if any(personal_busy_intervals(actor.pk, location, start, end)):
        raise ValidationError("این بازه با نوبت یا زمان رفت‌وآمد دیگری تداخل دارد.")
    block = create_busy_time(actor=actor, start=start, end=end, note="نوبت شخصی")
    return SpecialistPersonalAppointment.objects.create(user=actor, customer=customer, service=service, location=location, busy_time=block, start_at=start, end_at=end, price_toman=service.price_toman)


@transaction.atomic
def cancel(*, actor, appointment_id):
    _lock(actor)
    row = SpecialistPersonalAppointment.objects.select_for_update().filter(user=actor, pk=appointment_id).first()
    if row is None:
        raise PermissionDenied
    if row.is_cancelled:
        return row
    if row.payments.exists():
        raise ValidationError("نوبت دارای پرداخت ثبت‌شده است؛ ابتدا وضعیت مالی آن را تعیین کنید.")
    block = row.busy_time
    row.busy_time = None
    row.is_cancelled = True
    row.save(update_fields=["busy_time", "is_cancelled", "updated_at"])
    if block:
        block.delete()
    return row
