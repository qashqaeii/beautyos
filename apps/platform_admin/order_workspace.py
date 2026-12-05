"""Read-only order operations; never verifies a payment or grants entitlement."""
from datetime import timedelta
from uuid import UUID
from urllib.parse import urlencode
from django import forms
from django.core.paginator import Paginator
from django.db.models import Q, Exists, OuterRef, Count
from django.utils import timezone
from django.shortcuts import get_object_or_404
from apps.core.widgets import JalaliDateWidget
from apps.platform_admin.models import PlatformSubscriptionOrder, SubscriptionPlan

Order = PlatformSubscriptionOrder


class OrderFilters(forms.Form):
    q = forms.CharField(required=False, max_length=200, label="جستجو")
    order_status = forms.ChoiceField(required=False, label="وضعیت سفارش",
        choices=[("", "همه وضعیت‌ها"), *Order.Status.choices, ("recovery", "نیازمند بررسی")])
    plan = forms.ModelChoiceField(required=False, queryset=SubscriptionPlan.objects.all(), label="پلن")
    start = forms.DateField(required=False, label="از تاریخ", widget=JalaliDateWidget())
    end = forms.DateField(required=False, label="تا تاریخ", widget=JalaliDateWidget())
    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            raise forms.ValidationError("تاریخ شروع باید قبل از پایان باشد.")
        return data


def order_context(request):
    now = timezone.now()
    form = OrderFilters(request.GET)
    base = Order.objects.select_related("salon", "plan").filter(created_at__lte=now)
    later_verified = Order.objects.filter(salon_id=OuterRef("salon_id"),
        plan_id=OuterRef("plan_id"), status=Order.Status.VERIFIED,
        verified_at__gte=OuterRef("created_at"), verified_at__lte=now)
    base = base.annotate(has_later_purchase=Exists(later_verified))
    recovery = Q(status=Order.Status.PENDING, amount_toman__gt=0,
        created_at__lte=now-timedelta(hours=24), has_later_purchase=False)
    valid = form.is_valid()
    data = form.cleaned_data
    scoped = base
    if not valid:
        scoped = scoped.none()
    else:
        if data.get("start"):
            scoped = scoped.filter(created_at__date__gte=data["start"])
        if data.get("end"):
            scoped = scoped.filter(created_at__date__lte=data["end"])
        if data.get("plan"):
            scoped = scoped.filter(plan=data["plan"])
        q = data.get("q", "").strip()
        if q:
            q = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
            match = Q(salon__name__icontains=q) | Q(plan__name__icontains=q) | Q(provider_reference__icontains=q)
            if q.isascii() and q.isdigit() and len(q)<19:
                match |= Q(pk=int(q))
            try:
                match |= Q(request_key=UUID(q))
            except ValueError:
                pass
            scoped = scoped.filter(match)
    counts = scoped.aggregate(total=Count("pk"), pending=Count("pk",filter=Q(status=Order.Status.PENDING)),
        verified=Count("pk",filter=Q(status=Order.Status.VERIFIED,verified_at__isnull=False,verified_at__lte=now)),
        canceled=Count("pk",filter=Q(status=Order.Status.CANCELED)), recovery=Count("pk",filter=recovery))
    selected = data.get("order_status","")
    rows = scoped
    if selected == "recovery":
        rows = rows.filter(recovery)
    elif selected == "verified":
        rows = rows.filter(status=Order.Status.VERIFIED,verified_at__isnull=False,verified_at__lte=now)
    elif selected:
        rows = rows.filter(status=selected)
    rows = rows.order_by("-created_at","-pk")
    params = {k:request.GET[k] for k in ("q","plan","start","end","order_status") if request.GET.get(k)}
    params["tab"]="orders"
    common = {k:v for k,v in params.items() if k!="order_status"}
    cards = [(key,label,fa,counts[count],icon,urlencode({**common,"order_status":key}))
        for key,label,fa,count,icon in (
        ("","Total Orders","کل سفارش‌ها","total","shopping-bag"),
        ("pending","Pending Payments","در انتظار پرداخت","pending","hourglass"),
        ("verified","Verified Orders","تأییدشده","verified","badge-check"),
        ("canceled","Canceled Orders","لغوشده","canceled","circle-x"),
        ("recovery","Payment Recovery","نیازمند بررسی · بیش از ۲۴ ساعت","recovery","refresh-cw"))]
    detail = None
    raw = request.GET.get("order","")
    if raw.isascii() and raw.isdigit() and len(raw)<19:
        detail = get_object_or_404(base,pk=int(raw))
    page = Paginator(rows,25).get_page(request.GET.get("page"))
    page_query = urlencode(params)
    return {"order_form":form,"order_cards":cards,"order_status":selected,"order_detail":detail,
        "page":page,"page_query":page_query,"order_return":urlencode({**params,"page":page.number}),
        "order_filtered":bool(common.keys()-{"tab"} or selected)}
