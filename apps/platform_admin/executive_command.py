"""Read-only executive summary; platform revenue is not salon turnover."""
from datetime import timedelta
from collections import Counter
import jdatetime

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
    # Use the existing budget and health definitions, not new competing scores.
    from apps.platform_admin.platform_budget import month_report
    from apps.platform_admin.customer_success import health_snapshot
    month = jdatetime.date.fromgregorian(date=timezone.localdate(now))
    budget = month_report(month.year, month.month, now=now)
    for line in budget["lines"]:
        target = line["target"]
        line["percent"] = round(100 * line["actual"] / target, 1) if target else None
        line["width"] = min(100, max(0, round(line["percent"]))) if line["percent"] is not None else 0
    segments = Counter(row["segment"] for row in health_snapshot(now=now))
    health_rows = [{"label":label,"count":segments[key],"key":key} for key,label in (
        ("active","فعال مشاهده‌شده"), ("attention","نیازمند پیگیری"),
        ("unknown","داده ناکافی"), ("disabled","غیرفعال اداری"))]
    for stage in funnel["stages"]:
        stage["width"] = round(stage["overall"] or 0)
    # SVG uses numeric, locale-independent coordinates; dates remain Jalali.
    ceiling = max(1, (peak + 3) // 4) * 4
    for i, point in enumerate(points):
        point["x"] = f"{58 + 420*i/max(1,len(points)-1):.2f}"
        point["y"] = f"{108 - 96*point['amount']/ceiling:.2f}"
    line_points = " ".join(p["x"] + "," + p["y"] for p in points)
    axes = [{"y":108-24*i,"amount":ceiling*i//4} for i in range(5)]
    previous = finance["previous_receipts"]
    delta = round(100*(finance["receipts"]-previous)/previous,1) if previous else None
    return {"days":days,"periods":(7,30,90),"finance":finance,"north":north,
            "open_leads":leads.count(),"actions":[a for a in actions if a["count"]],
            "followups":followup_queue(now=now, limit=4),"funnel":funnel,"points":points,
            "peak":peak,"delta":delta,"all_actions":actions,
            "budget":budget,"health_rows":health_rows,"health_total":sum(segments.values()),
            "line_points":line_points,"area_points":"58,108 "+line_points+" 478,108",
            "axes":axes,"new_leads":SalesLead.objects.filter(created_at__gte=start,created_at__lte=now).count()}
