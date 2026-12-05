"""Observed acquisition performance; source labels are not verified attribution."""
from datetime import timedelta
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Count, Exists, OuterRef, Q, Min, Sum
from django.shortcuts import render
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalesLead, PlatformSubscriptionOrder, PlatformExpense, MarketingCampaign
from apps.platform_admin.unit_economics import unit_economics


def growth_metrics(*, days=30, now=None):
    now = now or timezone.now()
    start = timezone.localdate(now) - timedelta(days=days-1)
    cohort = SalesLead.objects.filter(created_at__date__gte=start, created_at__lte=now)
    paid = PlatformSubscriptionOrder.objects.filter(
        salon_id=OuterRef("salon_id"), status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now,
        verified_at__gte=OuterRef("created_at"),
    )
    cohort = cohort.annotate(observed_purchase=Exists(paid))
    totals = cohort.aggregate(total=Count("pk"), linked=Count("pk", filter=Q(salon_id__isnull=False)),
                              purchased=Count("pk", filter=Q(observed_purchase=True)))
    sources = list(cohort.order_by().values("source").annotate(
        total=Count("pk"), linked=Count("pk", filter=Q(salon_id__isnull=False)),
        purchased=Count("pk", filter=Q(observed_purchase=True)),
    ).order_by("-total", "source")[:30])
    for row in sources:
        row["ratio"] = round(100*row["purchased"]/row["total"], 1)
    stages = dict(cohort.order_by().values("stage").annotate(n=Count("pk")).values_list("stage", "n"))
    return {"days": days, "totals": totals, "sources": sources,
            "stages": [{"label": label, "count": stages.get(key, 0)} for key,label in SalesLead._meta.get_field("stage").choices],
            "ratio": round(100*totals["purchased"]/totals["total"], 1) if totals["total"] else None,
            "economics": unit_economics(days=days, now=now)}


@platform_required
@require_GET
def dashboard(request):
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in {"7", "30", "90"} else 30
    now = timezone.now()
    report = growth_metrics(days=days, now=now)
    today = timezone.localdate(now)
    start = today - timedelta(days=days-1)
    previous = growth_metrics(days=days, now=now-timedelta(days=days))
    def cpl(r):
        e = r["economics"]
        return int((Decimal(e["marketing_cost"])/r["totals"]["total"]).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if e["cost_records"] and r["totals"]["total"] else None
    def kpis(r):
        e = r["economics"]
        return [r["totals"]["total"], e["new_buyers"], e["marketing_cost"] if e["cost_records"] else None, cpl(r), e["cac"], r["ratio"]]
    labels = [
        ("New Leads", "سرنخ جدید", "users", ""),
        ("New Paying Customers", "اولین خرید تأییدشده سالن", "user-check", ""),
        ("Marketing Spend", "هزینه بازاریابی مستند", "wallet", "تومان"),
        ("Blended CPL", "هزینه تقریبی هر سرنخ", "target", "تومان"),
        ("Marketing CAC", "هزینه تقریبی جذب خریدار", "user-round-plus", "تومان"),
        ("Observed Purchase Ratio", "نسبت مشاهده‌شده خرید بعدی", "filter", "٪"),
    ]
    report["kpis"] = [
        dict(title=label[0], subtitle=label[1], icon=label[2], unit=label[3], value=value,
             previous=prev, comparable=prev is not None and value is not None)
        for label,value,prev in zip(labels,kpis(report),kpis(previous))
    ]
    leads = dict(SalesLead.objects.filter(created_at__date__gte=start, created_at__lte=now)
        .order_by().annotate(day=TruncDate("created_at")).values("day").annotate(n=Count("pk")).values_list("day","n"))
    first = PlatformSubscriptionOrder.objects.filter(status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now).order_by().values("salon_id").annotate(first_at=Min("verified_at")).filter(first_at__date__gte=start)
    buyers = Counter(timezone.localdate(row["first_at"]) for row in first)
    spend = {row["paid_on"]:row for row in PlatformExpense.objects.filter(category="marketing", voided_at__isnull=True, paid_on__range=(start,today)).order_by().values("paid_on").annotate(total=Sum("amount_toman"), records=Count("pk"))}
    points = []
    for i in range(days):
        day = start + timedelta(days=i)
        points.append({"date":day.isoformat(),"leads":leads.get(day,0),"buyers":buyers.get(day,0)})
    report["trend"] = points
    report["has_trend"] = any(p["leads"] or p["buyers"] for p in points)
    efficiency = []
    for offset in range(0, days, 7):
        dates = [start+timedelta(days=i) for i in range(offset,min(offset+7,days))]
        n = sum(buyers[d] for d in dates)
        records = sum(spend.get(d,{}).get("records",0) for d in dates)
        cost = sum(spend.get(d,{}).get("total",0) for d in dates)
        efficiency.append({"date":dates[0].isoformat(),"value":int((Decimal(cost)/n).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if records and n else None})
    report["efficiency"] = efficiency
    report["has_efficiency"] = any(p["value"] is not None for p in efficiency)
    report["unmapped"] = MarketingCampaign.objects.filter(channel_ref__isnull=True).count()
    report["unknown_sources"] = SalesLead.objects.filter(created_at__date__gte=start,created_at__lte=now).filter(Q(source="")|Q(source__isnull=True)).count()
    for row in report["sources"]:
        row["share"] = round(100*row["total"]/report["totals"]["total"],1)
    return render(request, "platform_admin/growth_dashboard.html", report)
