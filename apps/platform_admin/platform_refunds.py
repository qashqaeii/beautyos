"""Document completed refunds without gateway calls or entitlement mutations."""
from datetime import timedelta
from django import forms
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Sum
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.core.utils.dates import parse_jalali_date, to_jalali
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformRefund, PlatformSubscriptionOrder


@transaction.atomic
def record_refund(*, order_id, amount, refunded_on, reference, reason, actor):
    order = PlatformSubscriptionOrder.objects.select_for_update().get(pk=order_id)
    reference = reference.strip()
    reason = reason.strip()
    if order.status != "verified" or not order.verified_at:
        raise ValidationError("سفارش باید پرداخت تأییدشده داشته باشد.")
    if not reference or len(reference) > 120 or not reason or len(reason) > 300:
        raise ValidationError("مرجع و دلیل بازپرداخت الزامی هستند.")
    if refunded_on < timezone.localdate(order.verified_at) or refunded_on > timezone.localdate():
        raise ValidationError("تاریخ بازپرداخت نامعتبر است.")
    refunded = order.refunds.aggregate(total=Sum("amount_toman"))["total"] or 0
    if amount <= 0 or amount > order.amount_toman - refunded:
        raise ValidationError("مبلغ از مانده قابل بازپرداخت بیشتر است یا مثبت نیست.")
    try:
        with transaction.atomic():
            return PlatformRefund.objects.create(order=order, amount_toman=amount,
                refunded_on=refunded_on, reference=reference, reason=reason, recorded_by=actor)
    except IntegrityError as exc:
        raise ValidationError("مرجع بازپرداخت تکراری یا سند نامعتبر است.") from exc


class RefundForm(forms.Form):
    order_id = forms.IntegerField(min_value=1, label="شماره سفارش تأییدشده")
    amount = forms.IntegerField(min_value=1, max_value=9223372036854775807, label="مبلغ برگشتی (تومان)")
    refunded_on = forms.CharField(max_length=10, label="تاریخ شمسی بازپرداخت")
    reference = forms.CharField(max_length=120, label="مرجع بانکی یکتا")
    reason = forms.CharField(max_length=300, label="دلیل بازپرداخت")
    confirmed = forms.BooleanField(label="بازپرداخت قبلاً خارج از این سامانه انجام شده است")

    def clean_refunded_on(self):
        try:
            return parse_jalali_date(self.cleaned_data["refunded_on"])
        except ValueError as exc:
            raise forms.ValidationError("تاریخ شمسی نامعتبر است.") from exc


def refund_summary(*, days=30, now=None):
    today = timezone.localdate(now or timezone.now())
    qs = PlatformRefund.objects.filter(refunded_on__gte=today-timedelta(days=days-1), refunded_on__lte=today)
    return {"total": qs.aggregate(total=Sum("amount_toman"))["total"] or 0, "count": qs.count()}


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    form = RefundForm(request.POST if request.method == "POST" else None,
                      initial={"refunded_on": to_jalali(timezone.localdate())})
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        data.pop("confirmed")
        try:
            record_refund(**data, actor=request.user)
        except PlatformSubscriptionOrder.DoesNotExist:
            form.add_error("order_id", "سفارش یافت نشد.")
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return redirect("platform_admin:platform_refunds")
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in {"7", "30", "90"} else 30
    qs = PlatformRefund.objects.select_related("order__salon", "recorded_by")
    return render(request, "platform_admin/platform_refunds.html", {"form": form,
        "summary": refund_summary(days=days), "days": days,
        "page": Paginator(qs, 25).get_page(request.GET.get("page"))})
