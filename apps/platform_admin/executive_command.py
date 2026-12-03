"""Read-only executive summary; platform revenue is not salon turnover."""
from datetime import timedelta

from django.db.models import Exists, OuterRef, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.urls import reverse

from apps.core.utils.dates import to_jalali
from apps.platform_admin.models import (
    PlatformActivityEvent, PlatformSubscriptionOrder, SalonSubscription,
    SalesLead, SupportTicket,
)
from apps.platform_admin.saas_finance import finance_metrics
from apps.platform_admin.conversion_funnel import funnel_metrics, ACTIVATION_EVENTS
from apps.platform_admin.followups import followup_queue
from apps.salons.models import Salon


def executive_snapshot(*, days=30, now=None):
    if days not in (7, 30, 90):
        raise ValueError("Unsupported period")
    now = now or timezone.now()
    start = now - timedelta(days=days)
    finance = finance_metrics(days=days, now=now)
    health = finance["health"]
    orders = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now,
    )
    paid = orders.filter(amount_toman__gt=0, salon_id=OuterRef("salon_id"),
                         plan_id=OuterRef("plan_id"))
    activity = PlatformActivityEvent.objects.filter(
        salon_id=OuterRef("salon_id"), kind__in=ACTIVATION_EVENTS,
        occurred_at__gte=now-timedelta(days=7), occurred_at__lte=now,
    )
    north = SalonSubscription.objects.filter(
        status=SalonSubscription.Status.ACTIVE, starts_at__lte=now, ends_at__gt=now,
    ).filter(Exists(paid), Exists(activity)).order_by().values("salon_id").distinct().count()
    leads = SalesLead.objects.filter(created_at__lte=now).exclude(stage__in=("won", "lost"))
    due = leads.filter(next_followup__lte=now).count()
    tickets = SupportTicket.objects.filter(status__in=(SupportTicket.Status.OPEN, SupportTicket.Status.IN_PROGRESS)).count()
    setup = Salon.objects.filter(settings__onboarding_completed_at__isnull=True).count()
    actions = [
        {"label":"پیگیری فروش سررسیدشده","count":due,"route":reverse("platform_admin:sales_list")+"?stage=due","icon":"target","reason":"موعد پیگیری گذشته یا امروز فرا رسیده است."},
        {"label":"اشتراک نزدیک انقضا","count":health["expiring_soon"],"route":reverse("platform_admin:subscriptions")+"#subscription-health-heading","icon":"calendar-clock","reason":"اشتراک معتبر با پایان اعتبار تا ۷ روز آینده."},
        {"label":"درخواست پشتیبانی باز","count":tickets,"route":reverse("platform_admin:support_center"),"icon":"headset","reason":"درخواست باز یا در حال پیگیری."},
        {"label":"راه‌اندازی ناتمام","count":setup,"route":reverse("platform_admin:salons")+"?status=setup","icon":"store","reason":"زمان تکمیل راه‌اندازی ثبت نشده است."},
    ]
    # A mature cohort is deliberately independent of the dashboard cash window.
    funnel = funnel_metrics(days=90, horizon=30, now=now)
    for stage in funnel["stages"]:
        stage["width"] = stage["overall"] or 0
    daily = dict(orders.filter(verified_at__gte=start).annotate(day=TruncDate("verified_at"))
                 .order_by().values("day").annotate(total=Sum("amount_toman")).values_list("day","total"))
    first, last = timezone.localdate(start), timezone.localdate(now)
    points = [{"day":to_jalali(first+timedelta(days=i)), "amount":daily.get(first+timedelta(days=i),0)}
              for i in range((last-first).days+1)]
    peak = max((p["amount"] for p in points), default=0)
    for i, p in enumerate(points):
        p["height"] = max(2, round(100*p["amount"]/peak)) if peak and p["amount"] else 0
        p["tick"] = i in (0, len(points)//2, len(points)-1)
    previous = finance["previous_receipts"]
    delta = round(100*(finance["receipts"]-previous)/previous,1) if previous else None
    return {"days":days,"periods":(7,30,90),"finance":finance,"north":north,
            "open_leads":leads.count(),"actions":[a for a in actions if a["count"]],
            "followups":followup_queue(now=now, limit=4),"funnel":funnel,"points":points,
            "peak":peak,"delta":delta}
