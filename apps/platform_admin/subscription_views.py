"""Read-only platform subscription inventory. Salon revenue is not SaaS revenue."""
from django.db.models import Count, Q, Sum
from django.core.paginator import Paginator
from django import forms
from datetime import timedelta
from urllib.parse import urlencode
from django.db import IntegrityError, transaction
from django.views.decorators.http import require_http_methods
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.shortcuts import render, get_object_or_404, redirect

from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalonSubscription, SubscriptionPlan, SubscriptionChangeLog, PlatformSubscriptionOrder
from apps.platform_admin.subscription_health import subscription_health
from apps.platform_admin.subscription_lifecycle import change_subscription


class PlanForm(forms.ModelForm):
    class Meta:
        model = SubscriptionPlan
        fields = ("code", "name", "price_toman", "period_days", "trial_days", "description", "is_active")
        labels = {"code":"کد پلن", "name":"نام پلن", "price_toman":"قیمت (تومان)", "period_days":"مدت اعتبار (روز)", "trial_days":"دوره آزمایشی (روز)", "description":"توضیحات", "is_active":"فعال برای فروش"}


@platform_required
@require_http_methods(["GET","POST"])
def subscriptions(request):
    tabs = [("overview","Subscription Overview","نمای کلی"),("subscriptions","Subscriptions","اشتراک‌ها"),
            ("plans","Pricing Plans","پلن‌ها"),("renewals","Renewal Center","تمدیدها"),
            ("orders","Subscription Orders","سفارش‌ها"),("history","Subscription History","تاریخچه")]
    tab = request.GET.get("tab", "subscriptions" if request.GET.get("status") else "overview")
    if tab not in {x[0] for x in tabs}:
        tab = "overview"
    now = timezone.now()
    status = request.GET.get("status", "")
    allowed = dict(SalonSubscription.Status.choices)
    items = SalonSubscription.objects.select_related("salon", "plan").order_by("ends_at", "pk")
    if status in allowed:
        items = items.filter(status=status)
    else:
        status = ""
    q = request.GET.get("q","").strip()[:200]
    if q:
        items = items.filter(Q(salon__name__icontains=q)|Q(plan__name__icontains=q))
    plans = SubscriptionPlan.objects.annotate(enrolled=Count("subscriptions"), active_enrolled=Count(
        "subscriptions",filter=Q(subscriptions__status=SalonSubscription.Status.ACTIVE,
            subscriptions__starts_at__lte=now,subscriptions__ends_at__gt=now))).order_by("price_toman","pk")
    plan_id = request.POST.get("plan_id","") if request.method=="POST" else request.GET.get("edit","")
    instance = get_object_or_404(SubscriptionPlan, pk=int(plan_id)) if plan_id.isdigit() and int(plan_id)>0 else None
    plan_form = PlanForm(request.POST if request.method=="POST" else None, instance=instance)
    if request.method=="POST":
        tab="plans"
        if plan_form.is_valid():
            try:
                with transaction.atomic():
                    plan_form.save()
            except IntegrityError:
                plan_form.add_error("code","کد پلن تکراری است.")
            else:
                messages.success(request,"پلن ذخیره شد؛ مبلغ سفارش‌های قبلی تغییر نکرد.")
                return redirect(request.path+"?tab=plans")
    orders = PlatformSubscriptionOrder.objects.select_related("salon","plan").order_by("-created_at","-pk")
    verified = orders.filter(status=PlatformSubscriptionOrder.Status.VERIFIED,verified_at__isnull=False,verified_at__lte=now)
    changes = SubscriptionChangeLog.objects.select_related("subscription__salon","actor").order_by("-changed_at","-pk")
    raw = request.GET.get("horizon","7")
    horizon = int(raw) if raw in ("7","14","30") else 7
    health = subscription_health(now=now,horizon_days=horizon)
    renewal = SalonSubscription.objects.filter(status=SalonSubscription.Status.ACTIVE,starts_at__lte=now,
        ends_at__gt=now,ends_at__lte=now+timedelta(days=horizon)).select_related("salon","plan").order_by("ends_at","pk")
    querysets={"subscriptions":items,"orders":orders,"history":changes,"renewals":renewal}
    page=Paginator(querysets.get(tab,items),25).get_page(request.GET.get("page"))
    from apps.platform_admin.saas_finance import finance_metrics
    finance=finance_metrics(now=now) if tab=="overview" else {}
    return render(request,"platform_admin/subscriptions.html",{
        "tabs":tabs,"tab":tab,"plans":plans,"plan_form":plan_form,"edit_plan":instance,
        "show_plan_form":request.method=="POST" or bool(instance) or request.GET.get("new")=="1",
        "recent_orders":orders[:20],"verified_order_count":verified.count(),
        "verified_revenue_toman":verified.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "health":health,"finance":finance,"recent_changes":changes[:15],"subscriptions":items[:100],
        "status_filter":status,"statuses":allowed.items(),"q":q,"page":page,"horizon":horizon,
        "page_query":urlencode({"tab":tab,"status":status,"q":q,"horizon":horizon}),
        "subscriptions_total":SalonSubscription.objects.count(),"unassigned_count":_unassigned_count(),
        "expired_count":SalonSubscription.objects.filter(status=SalonSubscription.Status.EXPIRED).count(),
        "canceled_count":SalonSubscription.objects.filter(status=SalonSubscription.Status.CANCELED).count(),
    })



def _unassigned_count():
    from apps.salons.models import Salon
    return Salon.objects.filter(platform_subscription__isnull=True).count()


@platform_required
@require_POST
def correct_subscription_status(request, subscription_id):
    """Restricted status correction, never an activation, extension or charge."""
    subscription = get_object_or_404(SalonSubscription, pk=subscription_id)
    target = request.POST.get("status", "")
    reason = request.POST.get("reason", "")
    allowed = {SalonSubscription.Status.EXPIRED, SalonSubscription.Status.CANCELED,
               SalonSubscription.Status.PAST_DUE}
    if target not in allowed:
        messages.error(request, "فعال‌سازی یا تمدید فقط پس از پیاده‌سازی تأیید پرداخت مجاز است.")
        return redirect("platform_admin:subscriptions")
    if target == SalonSubscription.Status.EXPIRED and subscription.ends_at > timezone.now():
        messages.error(request, "اشتراک هنوز از نظر تاریخ منقضی نشده است.")
        return redirect("platform_admin:subscriptions")
    try:
        _, changed = change_subscription(
            subscription_id=subscription.pk, new_status=target,
            new_ends_at=subscription.ends_at, reason=reason,
            actor=request.user, source="operator",
        )
    except ValidationError as exc:
        messages.error(request, "؛ ".join(exc.messages))
    else:
        messages.success(request, "وضعیت اشتراک ثبت شد." if changed else "تغییری لازم نبود.")
    return redirect("platform_admin:subscriptions")
