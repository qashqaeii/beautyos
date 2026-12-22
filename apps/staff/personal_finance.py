"""Personal receipts, separate from salon commission accounting."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from apps.staff.models import SpecialistPersonalAppointment, SpecialistPersonalPayment


def _require(actor):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied


@transaction.atomic
def record_payment(*, actor, appointment_id, amount_toman, note=""):
    _require(actor)
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    row = SpecialistPersonalAppointment.objects.select_for_update().filter(user=actor, pk=appointment_id).first()
    if row is None:
        raise PermissionDenied
    if row.is_cancelled:
        raise ValidationError("نوبت لغو شده است.")
    paid = row.payments.aggregate(total=Sum("amount_toman"))["total"] or 0
    if not isinstance(amount_toman, int) or amount_toman <= 0 or paid + amount_toman > row.price_toman:
        raise ValidationError("مبلغ پرداخت از مانده قابل دریافت بیشتر است یا معتبر نیست.")
    payment = SpecialistPersonalPayment(appointment=row, amount_toman=amount_toman, note=note)
    payment.full_clean()
    payment.save()
    return payment


def summary(actor):
    _require(actor)
    rows = SpecialistPersonalAppointment.objects.filter(user=actor, is_cancelled=False)
    booked = rows.aggregate(total=Sum("price_toman"))["total"] or 0
    received = SpecialistPersonalPayment.objects.filter(appointment__user=actor, appointment__is_cancelled=False).aggregate(total=Sum("amount_toman"))["total"] or 0
    return {"booked": booked, "received": received, "remaining": booked - received}
