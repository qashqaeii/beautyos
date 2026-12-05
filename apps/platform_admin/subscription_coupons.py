"""Coupon capacity reserved at order creation; canceled orders release capacity."""
from django import forms
from datetime import timedelta
from urllib.parse import urlencode
from django.urls import reverse
from django.db.models import F
from apps.core.widgets import JalaliDateWidget
from apps.core.utils.dates import to_jalali
from apps.platform_admin.models import SubscriptionPlan, CouponRedemption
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
    starts_on = JalaliDateField(label="شروع اعتبار شمسی", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))
    ends_on = JalaliDateField(label="پایان اعتبار شمسی", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))

    class Meta:
        model = SubscriptionCoupon
        fields = ("code","kind","value","starts_on","ends_on","max_uses","plan","campaign","is_active")
        labels = {"code":"کد لاتین","kind":"نوع تخفیف","value":"درصد یا مبلغ تومان","max_uses":"سقف استفاده",
                  "plan":"پلن محدود (اختیاری)","campaign":"کمپین مرتبط (اختیاری)","is_active":"فعال"}

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.fields.values():
            field.error_messages.update(required="تکمیل این فیلد الزامی است.", invalid="مقدار معتبر نیست.")
        self.fields["code"].widget.attrs.update(dir="ltr", placeholder="welcome20")
        self.fields["plan"].empty_label="همه پلن‌ها"
        self.fields["campaign"].empty_label="بدون کمپین"
        self.fields["max_uses"].min_value=1
        self.fields["value"].min_value=1

    def clean_code(self):
        return self.cleaned_data["code"].lower()

    def clean(self):
        data=super().clean()
        if data.get("starts_on") and data.get("ends_on") and data["ends_on"] < data["starts_on"]:
            self.add_error("ends_on","تاریخ پایان نامعتبر است.")
        if data.get("kind")=="percent" and not 1 <= (data.get("value") or 0) <= 99:
            self.add_error("value","درصد باید ۱ تا ۹۹ باشد.")
        if data.get("value") is not None and data["value"] < 1:
            self.add_error("value","مقدار تخفیف باید مثبت باشد.")
        if data.get("max_uses") is not None and data["max_uses"] < 1:
            self.add_error("max_uses","سقف استفاده باید حداقل یک باشد.")
        plan=data.get("plan")
        value=data.get("value")
        if plan and value is not None:
            discount=plan.price_toman*value//100 if data.get("kind")=="percent" else value
            if not 0 < discount < plan.price_toman:
                self.add_error("value","مبلغ تخفیف و مبلغ نهایی پلن باید مثبت باشند.")
        return data


@platform_required
@require_http_methods(["GET","POST"])
def desk(request):
    form=CouponForm(request.POST if request.method=="POST" else None)
    if request.method=="GET" and request.GET.get("duplicate","").isascii() and request.GET.get("duplicate","").isdigit() and len(request.GET["duplicate"])<18:
        original=get_object_or_404(SubscriptionCoupon,pk=int(request.GET["duplicate"]))
        form=CouponForm(initial={"kind":original.kind,"value":original.value,"max_uses":original.max_uses,
            "plan":original.plan_id,"campaign":original.campaign_id,"is_active":False,
            "starts_on":to_jalali(original.starts_on).strftime("%Y/%m/%d"),"ends_on":to_jalali(original.ends_on).strftime("%Y/%m/%d")})
    if request.method=="POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:subscription_coupons")
    today=timezone.localdate()
    coupons=SubscriptionCoupon.objects.select_related("plan","campaign").annotate(
        reserved=Count("redemptions",filter=Q(redemptions__order__status="pending")),
        used=Count("redemptions",filter=Q(redemptions__order__status="verified")),
        occupied=Count("redemptions",filter=~Q(redemptions__order__status="canceled") & Q(redemptions__isnull=False)))
    available=Q(is_active=True,starts_on__lte=today,ends_on__gte=today,occupied__lt=F("max_uses"))
    rules={"active":available,"ending":available & Q(ends_on__lte=today+timedelta(days=7)),
           "exhausted":Q(occupied__gte=F("max_uses")),"expired":Q(ends_on__lt=today),
           "scheduled":Q(is_active=True,starts_on__gt=today),"disabled":Q(is_active=False),
           "stale":Q(is_active=True,ends_on__lt=today),"used":Q(used__gt=0),"reserved":Q(reserved__gt=0)}
    counts={key:coupons.filter(rule).count() for key,rule in rules.items()}
    totals=CouponRedemption.objects.aggregate(used=Count("pk",filter=Q(order__status="verified")),reserved=Count("pk",filter=Q(order__status="pending")))
    kpis=[("Total Coupons","کل کدها","ticket",coupons.count(),""),
          ("Active Coupons","فعال و دارای ظرفیت","badge-check",counts["active"],"active"),
          ("Expiring Soon","نزدیک انقضا","calendar-clock",counts["ending"],"ending"),
          ("Redemptions","خرید تأییدشده","ticket-check",totals["used"],"used"),
          ("Reserved Uses","رزرو سفارش معلق","clock",totals["reserved"],"reserved"),
          ("Exhausted Coupons","ظرفیت تکمیل‌شده","circle-alert",counts["exhausted"],"exhausted")]
    scope=request.GET.get("scope","")
    if scope in rules: coupons=coupons.filter(rules[scope])
    else: scope=""
    kind=request.GET.get("kind","")
    if kind in ("percent","fixed"): coupons=coupons.filter(kind=kind)
    else: kind=""
    q=request.GET.get("q","").strip()[:100]
    if q: coupons=coupons.filter(Q(code__icontains=q)|Q(plan__name__icontains=q)|Q(campaign__name__icontains=q))
    layout="grid" if request.GET.get("layout")=="grid" else "table"
    query=urlencode(dict(q=q,kind=kind,scope=scope,layout=layout))
    page=Paginator(coupons.order_by("-created_at","-pk"),25).get_page(request.GET.get("page"))
    for item in page:
        item.remaining=max(0,item.max_uses-item.occupied)
        item.capacity_percent=min(100,int(100*item.occupied/item.max_uses))
        if not item.is_active: item.lifecycle="Disabled"
        elif item.ends_on<today: item.lifecycle="Expired"
        elif item.starts_on>today: item.lifecycle="Scheduled"
        elif not item.remaining: item.lifecycle="Exhausted"
        elif item.ends_on<=today+timedelta(days=7): item.lifecycle="Expiring Soon"
        else: item.lifecycle="Active"
    detail=None
    uses=None
    raw=request.GET.get("detail","")
    if raw.isascii() and raw.isdigit() and len(raw)<18:
        detail=get_object_or_404(SubscriptionCoupon,pk=int(raw))
        uses=Paginator(detail.redemptions.select_related("order","order__salon").order_by("-created_at","-pk"),20).get_page(request.GET.get("uses_page"))
    return render(request,"platform_admin/subscription_coupons.html",dict(form=form,page=page,kpis=kpis,counts=counts,
        q=q,kind=kind,scope=scope,layout=layout,query=query,detail=detail,uses=uses,
        plans=list(SubscriptionPlan.objects.values("id","price_toman","name")),
        show_form=bool(request.method=="POST" or request.GET.get("new") or request.GET.get("duplicate"))))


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
