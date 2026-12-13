"""Audited refund events and explicit account reconciliation."""
from datetime import date
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.audit.models import AuditLog
from apps.commissions.models import CommissionSettlement
from apps.expenses.models import Expense
from apps.finance.models import AccountMovement, FinancialAccount, Payment, Refund, SalonDebtPayment
from apps.packages.models import CustomerPackage

MAX_MONEY = 2**63 - 1


def amount_sum(qs, field="amount_toman"):
    return int(qs.aggregate(total=Sum(field))["total"] or 0)


def payment_refunded(payment):
    return sum(int(row.amount_toman) for row in payment.refunds.all() if row.salon_id==payment.salon_id)


def refund_total(salon, start, end):
    return amount_sum(Refund.scoped(salon).filter(created_at__gte=start, created_at__lt=end))


def _audit(salon, actor, obj, entity, message, meta):
    AuditLog.objects.create(salon=salon, actor=actor, action=AuditLog.Action.CREATE,
        entity_type=entity, entity_id=str(obj.pk), message=message, metadata=meta)


def _key(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("شناسه درخواست معتبر نیست.") from None


def _positive(amount):
    if not isinstance(amount, int) or not 0 < amount <= MAX_MONEY:
        raise ValidationError("مبلغ معتبر نیست.")


@transaction.atomic
def refund_payment(*, salon, payment_id, amount, reason, request_key, actor):
    from apps.customers.services import refresh_customer_stats

    key = _key(request_key)
    _positive(amount)
    reason = (reason or "").strip()
    if not reason or len(reason) > 255:
        raise ValidationError("علت استرداد را وارد کنید.")
    original = Payment.scoped(salon).filter(pk=payment_id).first()
    if original is None:
        raise ValidationError("پرداخت یافت نشد.")
    # Lock in the same order as appointment payment and checkout.
    if original.appointment_id:
        Appointment.scoped(salon).select_for_update().get(pk=original.appointment_id)
    payment = Payment.scoped(salon).select_for_update().get(pk=payment_id)
    def check(row):
        if (row.payment_id, row.amount_toman, row.reason) != (payment.pk, amount, reason):
            raise ValidationError("درخواست قبلاً با اطلاعات متفاوت ثبت شده است.")
        return row
    previous = Refund.scoped(salon).filter(request_key=key).first()
    if previous:
        return check(previous)
    if payment.status == Payment.Status.REFUNDED or amount > payment.paid_amount_toman - payment_refunded(payment):
        raise ValidationError("مبلغ استرداد بیش از دریافتی قابل برگشت است.")
    # Product returns require a stock reversal, not a generic receipt refund.
    if hasattr(payment, "product_sale"):
        raise ValidationError("استرداد محصول باید از مسیر برگشت کالا انجام شود.")
    row, created = Refund.objects.get_or_create(salon=salon, request_key=key, defaults={
        "payment":payment,"amount_toman":amount,"reason":reason})
    if not created:
        return check(row)
    from apps.loyalty.automation import reconcile_refund
    reconcile_refund(payment)
    refresh_customer_stats(payment.customer)
    _audit(salon, actor, row, "refund", "ثبت استرداد", {"payment_id":payment.pk,"amount_toman":amount})
    return row


def account_balance(account):
    moves=AccountMovement.scoped(account.salon)
    return int(account.opening_toman) + amount_sum(moves.filter(to_account=account)) - amount_sum(moves.filter(from_account=account))


def source_event(salon, kind, pk):
    """Return amount, date, direction and receipt method, always from the actual source."""
    models = {"payment":Payment, "refund":Refund, "expense":Expense, "commission":CommissionSettlement,
        "debt":SalonDebtPayment, "package":CustomerPackage}
    if kind=="guest_visit":
        from apps.staff.models import GuestVisitPayment
        row=GuestVisitPayment.scoped(salon).select_related("obligation").filter(pk=pk, obligation__salon=salon).first()
        if not row: raise ValidationError("گردش مهمان یافت نشد.")
        return row.amount_toman,timezone.localdate(row.created_at),row.obligation.kind=="rent",None
    if kind=="staff_period":
        from apps.finance.models import StaffPeriodPayment
        row=StaffPeriodPayment.scoped(salon).filter(pk=pk).first()
        if not row: raise ValidationError("گردش متخصص یافت نشد.")
        return row.amount_toman,timezone.localdate(row.created_at),row.kind=="rent",None
    model=models.get(kind)
    if model is None:
        raise ValidationError("نوع گردش معتبر نیست.")
    row=model.scoped(salon).filter(pk=pk).first()
    if not row:
        raise ValidationError("گردش مالی یافت نشد.")
    if kind == "payment":
        if row.status == Payment.Status.REFUNDED:
            raise ValidationError("رسید قدیمی باطل شده است.")
        return row.paid_amount_toman, timezone.localdate(row.created_at), True, row.method
    if kind == "refund":
        return row.amount_toman, timezone.localdate(row.created_at), False, row.payment.method
    if kind == "expense":
        return row.amount_toman, row.expense_date, False, None
    if kind == "commission":
        return row.amount_toman, timezone.localdate(row.settled_at), False, None
    if kind == "package":
        return row.price_paid_toman, timezone.localdate(row.purchased_at), True, None
    return row.amount_toman, timezone.localdate(row.created_at), False, None


@transaction.atomic
def post_movement(*, salon, kind, source_id=None, from_id=None, to_id=None, amount=None, request_key, note="", actor):
    """Transfers use one row for both sides; source posting is once per event."""
    key = _key(request_key)
    note = (note or "").strip()
    if len(note) > 255:
        raise ValidationError("توضیح بیش از حد طولانی است.")
    day = timezone.localdate()
    if kind == "transfer":
        if not from_id or not to_id or from_id == to_id:
            raise ValidationError("دو حساب متفاوت انتخاب کنید.")
        source_id = None
    elif kind in ("payment","refund","expense","commission","debt","package","staff_period","guest_visit"):
        amount, day, inbound, method = source_event(salon, kind, source_id)
        if (inbound and (from_id or not to_id)) or (not inbound and (to_id or not from_id)):
            raise ValidationError("جهت گردش با سند مطابقت ندارد.")
    elif kind in ("other_in","other_out"):
        source_id = None
        if not note or (kind == "other_in" and (from_id or not to_id)) or (kind == "other_out" and (to_id or not from_id)):
            raise ValidationError("حساب و علت ورود یا خروج وجه را مشخص کنید.")
    else:
        raise ValidationError("نوع گردش معتبر نیست.")
    _positive(amount)
    if day > timezone.localdate():
        raise ValidationError("گردش آینده قابل ثبت نیست.")
    ids={pk for pk in (from_id,to_id) if pk is not None}
    accounts={r.pk:r for r in FinancialAccount.scoped(salon).select_for_update().filter(pk__in=ids).order_by("pk")}
    if len(accounts)!=len(ids) or not ids or any(day<a.opening_day for a in accounts.values()):
        raise ValidationError("حساب یا تاریخ افتتاح معتبر نیست.")
    if kind in ("payment","refund") and method:
        account=accounts[to_id or from_id]
        if (method=="cash") != (account.kind=="cash"):
            raise ValidationError("نوع حساب با روش پرداخت مطابقت ندارد.")
    fields={"from_account_id":from_id,"to_account_id":to_id,"source_kind":kind,"source_id":source_id,
        "amount_toman":amount,"day":day,"note":note}
    def check(row):
        if any(getattr(row,k)!=v for k,v in fields.items()):
            raise ValidationError("درخواست قبلاً با اطلاعات متفاوت ثبت شده است.")
        return row
    previous=AccountMovement.scoped(salon).filter(request_key=key).first()
    if previous:
        return check(previous)
    if any(not account.is_active for account in accounts.values()):
        raise ValidationError("حساب غیرفعال است.")
    if source_id and AccountMovement.scoped(salon).filter(source_kind=kind,source_id=source_id).exists():
        raise ValidationError("این سند قبلاً به حساب تخصیص داده شده است.")
    if kind=="transfer" and account_balance(accounts[from_id])<amount:
        raise ValidationError("موجودی ثبت‌شده حساب مبدا کافی نیست.")
    from django.db import IntegrityError
    try:
        with transaction.atomic():
            row,created=AccountMovement.objects.get_or_create(salon=salon,request_key=key,defaults=fields)
    except IntegrityError:
        raise ValidationError("این گردش قبلاً ثبت شده است.") from None
    if not created:
        return check(row)
    _audit(salon,actor,row,"account_movement","ثبت گردش حساب",{"kind":kind,"amount_toman":amount})
    return row


@transaction.atomic
def configure_account(*, salon, account_id, name, active, actor):
    from apps.finance.models import AccountDefault
    account = FinancialAccount.scoped(salon).select_for_update().get(pk=account_id)
    name = name.strip()
    if not name or len(name) > 100:
        raise ValidationError("نام حساب معتبر نیست.")
    if not active and account_balance(account) != 0:
        raise ValidationError("قبل از غیرفعال‌سازی، مانده حساب را صفر کنید.")
    if FinancialAccount.scoped(salon).exclude(pk=account.pk).filter(name=name).exists():
        raise ValidationError("نام حساب تکراری است.")
    before = {"name": account.name, "active": account.is_active}
    account.name, account.is_active = name, active
    account.save(update_fields=["name", "is_active", "updated_at"])
    if not active:
        AccountDefault.scoped(salon).filter(account=account).delete()
    _audit(salon, actor, account, "financial_account", "ویرایش حساب", {"before": before, "name": name, "active": active})
    return account


@transaction.atomic
def set_default_account(*, salon, method, account_id, actor):
    from apps.finance.models import AccountDefault
    if method not in Payment.Method.values:
        raise ValidationError("روش پرداخت نامعتبر است.")
    account = FinancialAccount.scoped(salon).select_for_update().filter(pk=account_id, is_active=True).first()
    if account is None or (method == "cash") != (account.kind == "cash"):
        raise ValidationError("حساب فعال متناسب با روش پرداخت انتخاب کنید.")
    row, _ = AccountDefault.objects.update_or_create(salon=salon, method=method, defaults={"account": account})
    _audit(salon, actor, row, "account_default", "تنظیم حساب پیش‌فرض", {"method": method, "account_id": account.pk})
    return row


def allocate_default_receipts(*, salon, actor, limit=200):
    """Explicit reconciliation of existing receipts; never guesses the account."""
    from apps.finance.models import AccountDefault
    from uuid import uuid4
    defaults = {r.method:r.account for r in AccountDefault.scoped(salon).select_related("account") if r.account.is_active}
    posted = AccountMovement.scoped(salon).filter(source_kind="payment").values("source_id")
    receipts = Payment.scoped(salon).filter(paid_amount_toman__gt=0, method__in=defaults).exclude(status=Payment.Status.REFUNDED).exclude(pk__in=posted).order_by("created_at","pk")
    success = skipped = 0
    for receipt in receipts[:limit]:
        account = defaults[receipt.method]
        try:
            post_movement(salon=salon,kind="payment",source_id=receipt.pk,to_id=account.pk,request_key=uuid4(),actor=actor)
        except ValidationError:
            skipped += 1
        else:
            success += 1
    return success, skipped


def historical_balances(salon, rows):
    """Reconstruct effective-date balances including movements hidden by filters."""
    ids = {r.pk for r in rows}
    balances = dict(FinancialAccount.scoped(salon).values_list("pk","opening_toman"))
    result = {}
    for pk, src, dst, amount in AccountMovement.scoped(salon).order_by("day","pk").values_list("pk","from_account_id","to_account_id","amount_toman").iterator():
        if src in balances:
            balances[src] -= amount
        if dst in balances:
            balances[dst] += amount
        if pk in ids:
            result[pk] = (balances.get(src), balances.get(dst))
    for row in rows:
        row.from_balance_after, row.to_balance_after = result.get(row.pk,(None,None))
    return rows
