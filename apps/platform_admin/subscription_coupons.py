"""Coupon capacity reserved at order creation; canceled orders release capacity."""
from django import forms
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SubscriptionCoupon
from apps.platform_admin.marketing_campaigns import JalaliDateField


def discount_for_order(coupon, salon, plan):
    """Caller must hold the coupon row lock throughout order creation."""
    today = timezone.localdate()
    if not coupon.is_active or not coupon.starts_on <= today <= coupon.ends_on:
        raise ValidationError("کد تخفیف فعال نیست یا تاریخ اعتبار گذشته است.")
    if coupon.plan_id and coupon.plan_id != plan.pk:
        raise ValidationError("کد برای این پلن قابل استفاده نیست.")
    used = coupon.redemptions.exclude(order__status="canceled")
    if used.count() >= coupon.max_uses or used.filter(order__salon=salon).exists():
        raise ValidationError("ظرفیت استفاده تکمیل شده یا سالن قبلاً استفاده کرده است.")
    if coupon.kind == "percent":
        if not 1 <= coupon.value <= 99:
            raise ValidationError("درصد تخفیف نامعتبر است.")
        discount = plan.price_toman * coupon.value // 100
    elif coupon.kind == "fixed":
        discount = coupon.value
    else:
        raise ValidationError("نوع تخفیف نامعتبر است.")
    if not 0 < discount < plan.price_toman:
        raise ValidationError("مبلغ نهایی سفارش باید مثبت باشد.")
    return discount


class CouponForm(forms.ModelForm):
    starts_on = JalaliDateField(label="شروع اعتبار شمسی")
    ends_on = JalaliDateField(label="پایان اعتبار شمسی")

    class Meta:
        model = SubscriptionCoupon
        fields = ("code","kind","value","starts_on","ends_on","max_uses","plan","campaign","is_active")
        labels = {"code":"کد لاتین","kind":"نوع تخفیف","value":"درصد یا مبلغ تومان","max_uses":"سقف استفاده",
                  "plan":"پلن محدود (اختیاری)","campaign":"کمپین مرتبط (اختیاری)","is_active":"فعال"}

    def clean_code(self):
        return self.cleaned_data["code"].lower()

    def clean(self):
        data=super().clean()
        if data.get("starts_on") and data.get("ends_on") and data["ends_on"] < data["starts_on"]:
            self.add_error("ends_on","تاریخ پایان نامعتبر است.")
        if data.get("kind")=="percent" and not 1 <= (data.get("value") or 0) <= 99:
            self.add_error("value","درصد باید ۱ تا ۹۹ باشد.")
        return data


@platform_required
@require_http_methods(["GET","POST"])
def desk(request):
    form=CouponForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:subscription_coupons")
    coupons=SubscriptionCoupon.objects.select_related("plan","campaign").annotate(
        reserved=Count("redemptions",filter=Q(redemptions__order__status="pending")),
        used=Count("redemptions",filter=Q(redemptions__order__status="verified")),
        verified_discount=Sum("redemptions__discount_toman",filter=Q(redemptions__order__status="verified")))
    return render(request,"platform_admin/subscription_coupons.html",{
        "form":form,"page":Paginator(coupons,25).get_page(request.GET.get("page"))})


@platform_required
@require_POST
@transaction.atomic
def toggle(request,pk):
    coupon=get_object_or_404(SubscriptionCoupon.objects.select_for_update(),pk=pk)
    from django.http import HttpResponseBadRequest
    if request.POST.get("active") not in ("0", "1"):
        return HttpResponseBadRequest("وضعیت نامعتبر است.")
    coupon.is_active=request.POST.get("active")=="1"
    coupon.save(update_fields=["is_active","updated_at"])
    return redirect("platform_admin:subscription_coupons")
