"""Dated collaboration obligations; cash events posted through the shared ledger."""
from datetime import datetime
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.utils import timezone
from apps.finance.ledger import _audit, _key, _positive, amount_sum
from apps.salons.models import Salon, SalonMembership
from apps.staff.models import GuestVisit, GuestVisitObligation, GuestVisitPayment


def _owner(salon, actor):
    if not SalonMembership.objects.filter(salon=salon, user=actor, role=SalonMembership.Role.OWNER, is_active=True).exists():
        raise PermissionDenied


@transaction.atomic
def recognize_visit(*, salon, visit_id, actor):
    _owner(salon, actor)
    Salon.objects.select_for_update().get(pk=salon.pk)
    visit = GuestVisit.scoped(salon).select_for_update().filter(pk=visit_id, guest__salon=salon).first()
    if not visit or visit.cancelled or visit.mode not in ("fixed", "rent"):
        raise ValidationError("حضور برای ثبت تعهد ثابت یا اجاره معتبر نیست.")
    existing = GuestVisitObligation.scoped(salon).filter(visit=visit).first()
    if existing:
        return existing
    if timezone.make_aware(datetime.combine(visit.day, visit.end_time), timezone.get_current_timezone()) > timezone.now():
        raise ValidationError("تعهد پس از پایان زمان حضور و تأیید مالک ثبت می‌شود.")
    _positive(visit.amount)
    row = GuestVisitObligation.objects.create(salon=salon, visit=visit, kind=visit.mode, amount_toman=visit.amount)
    _audit(salon, actor, row, "guest_obligation", "تأیید تعهد حضور مهمان", {"visit_id":visit.pk,"kind":row.kind,"amount_toman":row.amount_toman})
    return row


@transaction.atomic
def pay_visit(*, salon, obligation_id, amount, request_key, note, actor):
    _owner(salon, actor)
    _positive(amount)
    key = _key(request_key)
    note = (note or "").strip()
    if len(note)>255:
        raise ValidationError("توضیح طولانی است.")
    Salon.objects.select_for_update().get(pk=salon.pk)
    row = GuestVisitObligation.scoped(salon).select_for_update().filter(pk=obligation_id, visit__salon=salon, visit__guest__salon=salon).first()
    if not row:
        raise ValidationError("تعهد یافت نشد.")
    previous = GuestVisitPayment.scoped(salon).filter(request_key=key).first()
    if previous:
        if (previous.obligation_id,previous.amount_toman,previous.note)!=(row.pk,amount,note):
            raise ValidationError("درخواست قبلاً با اطلاعات متفاوت ثبت شده است.")
        return previous
    if amount > row.amount_toman - amount_sum(row.payments.filter(salon=salon)):
        raise ValidationError("مبلغ بیش از مانده تعهد است.")
    payment = GuestVisitPayment.objects.create(salon=salon, obligation=row, amount_toman=amount, request_key=key, note=note)
    _audit(salon, actor, payment, "guest_payment", "ثبت پرداخت یا دریافت همکاری مهمان", {"obligation_id":row.pk,"kind":row.kind,"amount_toman":amount})
    return payment
