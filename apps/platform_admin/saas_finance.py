"""Verified subscription collections and explicitly labelled recurring-value estimate."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Count, Sum, OuterRef, Subquery, Exists, Q
from django.shortcuts import render
from django.http import HttpResponse
from django.db.models.functions import TruncDate
import csv
import jdatetime
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalonSubscription, PlatformSubscriptionOrder
from apps.platform_admin.subscription_health import subscription_health


def finance_metrics(*, days=30, now=None):
    now = now or timezone.now()
    start = now - timedelta(days=days)
    verified = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED,
        verified_at__isnull=False, verified_at__lte=now,
    )
    earlier = verified.filter(salon_id=OuterRef("salon_id"), verified_at__lt=OuterRef("verified_at"))
    current = verified.filter(verified_at__gte=start).annotate(repeat_purchase=Exists(earlier))
    previous = verified.filter(verified_at__gte=start-timedelta(days=days), verified_at__lt=start)
    receipts = current.aggregate(total=Sum("amount_toman"))["total"] or 0
    previous_receipts = previous.aggregate(total=Sum("amount_toman"))["total"] or 0
    # Only active subscriptions with a matching verified order enter this proxy.
    # Latest verified price snapshot, not mutable catalogue price.
    matching = verified.filter(salon_id=OuterRef("salon_id"), plan_id=OuterRef("plan_id"), period_days__gt=0).order_by("-verified_at", "-pk")
    active = SalonSubscription.objects.filter(
        status=SalonSubscription.Status.ACTIVE, starts_at__lte=now, ends_at__gt=now,
    ).annotate(last_amount=Subquery(matching.values("amount_toman")[:1]),
               last_period=Subquery(matching.values("period_days")[:1]))
    monthly = Decimal(0)
    covered = 0
    missing = 0
    for amount, period in active.values_list("last_amount", "last_period"):
        if amount is None or not period:
            missing += 1
            continue
        monthly += Decimal(amount) * Decimal(30) / Decimal(period)
        covered += 1
    rounded = lambda amount: int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    from apps.platform_admin.platform_expenses import expense_summary
    costs = expense_summary(days=days, now=now)
    from apps.platform_admin.platform_refunds import refund_summary
    refunds = refund_summary(days=days, now=now)
    from apps.platform_admin.unit_economics import unit_economics
    economics = unit_economics(days=days, now=now)
    repeat = current.filter(repeat_purchase=True)
    return {
        "economics": economics, "costs": costs, "refunds": refunds, "net_receipts": receipts - refunds["total"],
        "net_recorded_cash": receipts - costs["total"] - refunds["total"],
        "days": days, "receipts": receipts, "previous_receipts": previous_receipts,
        "orders": current.count(), "buyers": current.values("salon_id").distinct().count(),
        "repeat_orders": repeat.count(), "repeat_receipts": repeat.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "mrr": rounded(monthly) if covered else None,
        "arr": rounded(monthly * 12) if covered else None,
        "covered": covered, "missing": missing,
        "health": subscription_health(now=now),
        "plans": list(current.order_by().values("plan__name").annotate(
            orders=Count("pk"), buyers=Count("salon_id", distinct=True), receipts=Sum("amount_toman"),
        ).order_by("-receipts", "plan__name")),
    }


def dashboard_details(*, days, now, data):
    """Chart totals use exactly the same windows as the headline metrics."""
    from apps.platform_admin.models import PlatformExpense, PlatformRefund, PlatformExpenseSchedule
    from apps.platform_admin.platform_budget import month_report
    from apps.core.utils.dates import to_jalali

    today = timezone.localdate(now)
    start = now - timedelta(days=days)
    first = timezone.localdate(start)
    ledger_first = today - timedelta(days=days-1)
    orders = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__gte=start, verified_at__lte=now,
    )
    receipts = dict(orders.annotate(day=TruncDate("verified_at")).order_by().values("day")
                    .annotate(total=Sum("amount_toman")).values_list("day", "total"))
    expenses = dict(PlatformExpense.objects.filter(voided_at__isnull=True, paid_on__range=(ledger_first,today))
                    .order_by().values("paid_on").annotate(total=Sum("amount_toman")).values_list("paid_on","total"))
    refunds = dict(PlatformRefund.objects.filter(refunded_on__range=(ledger_first,today))
                   .order_by().values("refunded_on").annotate(total=Sum("amount_toman")).values_list("refunded_on","total"))
    trend = []
    for i in range((today-first).days+1):
        day = first+timedelta(days=i)
        income, expense, refund = receipts.get(day,0), expenses.get(day,0), refunds.get(day,0)
        trend.append({"label":to_jalali(day), "income":income, "expense":expense, "refund":refund,
                      "cash":income-expense-refund})
    # Build native SVG geometry on the server: no dependency on JS or icon rendering.
    highest = max((max(p["income"], p["expense"], p["refund"]) for p in trend), default=0)
    step = max(1, (highest+3)//4)
    ceiling = step*4
    def coords(key):
        return " ".join(f"{92+656*i/max(1,len(trend)-1):.2f},{190-156*p[key]/ceiling:.2f}"
                        for i,p in enumerate(trend))
    axes = [{"y":190-39*i,"value":step*i} for i in range(5)]
    for i,p in enumerate(trend):
        p["x"] = f"{92+656*i/max(1,len(trend)-1):.2f}"
        p["income_y"] = f"{190-156*p['income']/ceiling:.2f}"
        p["expense_y"] = f"{190-156*p['expense']/ceiling:.2f}"
        p["refund_y"] = f"{190-156*p['refund']/ceiling:.2f}"
        p["tick"] = i in {0,(len(trend)-1)//3,2*(len(trend)-1)//3,len(trend)-1}
    jd = jdatetime.date.fromgregorian(date=today)
    budget = month_report(jd.year,jd.month,now=now)
    budget_lines = budget["lines"]
    for row in budget_lines:
        row["width"] = min(100,max(0,round(100*row["actual"]/row["target"]))) if row["target"] else 0
    categories = dict(PlatformExpense._meta.get_field("category").choices)
    for row in data["costs"]["categories"]:
        row["label"] = categories.get(row["category"], row["category"])
        row["width"] = round(100*row["total"]/data["costs"]["total"]) if data["costs"]["total"] else 0
    schedules = PlatformExpenseSchedule.objects.filter(is_active=True)
    upcoming = schedules.filter(next_due__gt=today,next_due__lte=today+timedelta(days=30))
    paid_buyers = orders.filter(amount_toman__gt=0).values("salon_id").distinct().count()
    return {"trend":trend,"axes":axes,"income_line":coords("income"),"expense_line":coords("expense"),
            "refund_line":coords("refund"),"budget_report":budget,"budget_lines":budget_lines,
            "budget_month":f"{jd.year}/{jd.month:02d}", "upcoming_count":upcoming.count(),
            "upcoming_amount":upcoming.aggregate(total=Sum("expected_toman"))["total"] or 0,
            "overdue_count":schedules.filter(next_due__lte=today).count(),
            "paid_buyers":paid_buyers,
            "average_receipt":round(data["receipts"]/paid_buyers) if paid_buyers else None,
            "revenue_change":round(100*(data["receipts"]-data["previous_receipts"])/data["previous_receipts"],1)
                if data["previous_receipts"] else None}


def revenue_details(*, days, now, data):
    """Read-only collection analysis with aligned rolling periods."""
    from apps.core.utils.dates import to_jalali

    start = now - timedelta(days=days)
    prior = start - timedelta(days=days)
    verified = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now,
    )
    current = verified.filter(verified_at__gte=start)
    previous = verified.filter(verified_at__gte=prior, verified_at__lt=start)
    def daily(qs):
        return dict(qs.annotate(day=TruncDate("verified_at")).order_by()
                    .values("day").annotate(total=Sum("amount_toman")).values_list("day","total"))
    curr, prev = daily(current), daily(previous)
    first, prev_first, today = map(timezone.localdate, (start, prior, now))
    points = []
    for i in range((today-first).days+1):
        day, old_day = first+timedelta(days=i), prev_first+timedelta(days=i)
        points.append({"date":to_jalali(day),"prior_date":to_jalali(old_day),
                       "current":curr.get(day,0),"previous":prev.get(old_day,0)})
    peak = max((max(p["current"],p["previous"]) for p in points),default=0)
    step = max(1,(peak+3)//4)
    for i,p in enumerate(points):
        p["x"] = f"{100+650*i/max(1,len(points)-1):.2f}"
        p["y"] = f"{190-156*p['current']/(step*4):.2f}"
        p["old_y"] = f"{190-156*p['previous']/(step*4):.2f}"
        p["tick"] = i in {0,(len(points)-1)//3,2*(len(points)-1)//3,len(points)-1}
    paid = verified.filter(amount_toman__gt=0)
    paid_current = paid.filter(verified_at__gte=start)
    earlier = paid.filter(salon_id=OuterRef("salon_id")).filter(
        Q(verified_at__lt=OuterRef("verified_at")) |
        Q(verified_at=OuterRef("verified_at"),pk__lt=OuterRef("pk")))
    classified = paid_current.annotate(is_repeat=Exists(earlier))
    first_orders = classified.filter(is_repeat=False)
    repeat = classified.filter(is_repeat=True)
    colors = ["#a66e72","#718d80","#bb9868","#8e84aa","#cf9e98","#789aa6"]
    total = data["receipts"]
    offset = 0
    plans = []
    # Group by actual plan identity, not just its mutable display name.
    plan_rows = current.order_by().values("plan_id","plan__name").annotate(
        orders=Count("pk"),buyers=Count("salon_id",distinct=True),receipts=Sum("amount_toman")
    ).order_by("-receipts","plan_id")
    for i,row in enumerate(plan_rows):
        share = 100*row["receipts"]/total if total else 0
        row.update(share=round(share,1),arc=f"{share:.6f} {100-share:.6f}",
                   offset=f"{-offset:.6f}",color=colors[i%len(colors)])
        offset += share
        plans.append(row)
    return {
        "revenue_points":points,"revenue_peak":peak,
        "revenue_axes":[{"y":190-39*i,"value":step*i} for i in range(5)],
        "current_line":" ".join(p["x"]+","+p["y"] for p in points),
        "previous_line":" ".join(p["x"]+","+p["old_y"] for p in points),
        "first_orders_count":first_orders.count(),
        "first_receipts":first_orders.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "paid_repeat_orders":repeat.count(),
        "paid_repeat_receipts":repeat.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "revenue_plans":plans,
        "recent_sales":list(paid_current.select_related("salon","plan").order_by("-verified_at","-pk")[:10]),
    }


@platform_required
@require_GET
def dashboard(request):
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in {"7", "30", "90"} else 30
    now = timezone.now()
    data = finance_metrics(days=days,now=now)
    details = dashboard_details(days=days,now=now,data=data)
    tabs = [("overview","نمای مالی"),("revenue","درآمدها"),("expenses","هزینه‌ها"),
            ("budget","بودجه"),("refunds","بازپرداخت‌ها"),("economics","اقتصاد مشتری")]
    tab = request.GET.get("tab","overview")
    if tab not in dict(tabs):
        tab = "overview"
    if tab == "revenue":
        details.update(revenue_details(days=days,now=now,data=data))
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="beautyos-finance.csv"'
        response["Cache-Control"] = "no-store"
        response.write("\ufeff")
        writer = csv.writer(response)
        if tab == "revenue":
            writer.writerow(["تاریخ جاری","وصول جاری","تاریخ دوره قبل","وصول دوره قبل"])
            for p in details["revenue_points"]:
                writer.writerow([p["date"],p["current"],p["prior_date"],p["previous"]])
            return response
        writer.writerow(["تاریخ شمسی","وصول تأییدشده","هزینه ثبت‌شده","بازپرداخت ثبت‌شده","خالص جریان نقد ثبت‌شده"])
        for point in details["trend"]:
            writer.writerow([point["label"],point["income"],point["expense"],point["refund"],point["cash"]])
        return response
    return render(request,"platform_admin/saas_finance.html",{**data,**details,"tabs":tabs,"tab":tab})
