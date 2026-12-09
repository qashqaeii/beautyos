"""Read-only specialist commission ledger; cash and entitlement are distinct."""
from datetime import timedelta
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import F, Q, Sum
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from apps.commissions.models import CommissionEntry, CommissionSettlement
from apps.core.utils.dates import jalali_month_bounds, parse_jalali_date_loose, to_jalali
from apps.dashboard.role_services import day_bounds
from apps.dashboard.personal_appointments import _positive_id


def ledger_amount(row):
    # Voided partly paid entries retain actual paid entitlement; reversal
    # entries subsequently offset it, as in the commission service.
    return row.settled_amount_toman if row.status == CommissionEntry.Status.VOID else row.commission_amount_toman


def render_finance(request, profile):
    own = CommissionEntry.scoped(request.salon).filter(staff=profile)
    own = own.filter(Q(appointment__isnull=True) | Q(appointment__salon=request.salon,
        appointment__staff=profile, appointment__service__salon=request.salon))
    cash = CommissionSettlement.scoped(request.salon).filter(staff=profile)
    active = own.exclude(status=CommissionEntry.Status.VOID)
    void_paid = own.filter(status=CommissionEntry.Status.VOID, settled_amount_toman__gt=0)
    ledger = own.filter(Q(status__in=[CommissionEntry.Status.RECOGNIZED, CommissionEntry.Status.SETTLED]) |
                        Q(status=CommissionEntry.Status.VOID, settled_amount_toman__gt=0))
    earned = (active.aggregate(n=Sum("commission_amount_toman"))["n"] or 0) + (void_paid.aggregate(n=Sum("settled_amount_toman"))["n"] or 0)
    paid = cash.aggregate(n=Sum("amount_toman"))["n"] or 0
    net_due = active.filter(status=CommissionEntry.Status.RECOGNIZED).aggregate(
        n=Sum(F("commission_amount_toman")-F("settled_amount_toman")))["n"] or 0
    outstanding = max(net_due,0)
    credit = max(-net_due,0)
    today = timezone.localdate()
    first, last = jalali_month_bounds(today)
    period = request.GET.get("period","month")
    if period == "previous":
        first,last = jalali_month_bounds(first-timedelta(days=1))
    elif period == "custom":
        start = parse_jalali_date_loose(request.GET.get("from","")[:32])
        end = parse_jalali_date_loose(request.GET.get("to","")[:32])
        if start and end and start <= end <= today and (end-start).days <= 365:
            first,last = start,end
        else:
            period = "month"
    else:
        period = "month"
    if period == "month":
        last = today
    start,_ = day_bounds(first)
    _,end = day_bounds(last)
    period_rows = ledger.filter(created_at__gte=start, created_at__lt=end)
    period_cash = cash.filter(settled_at__gte=start, settled_at__lt=end)
    # Aggregate signed movements in local dates; negative reversals are visible.
    values = {}
    for source, field in [(period_rows.exclude(status=CommissionEntry.Status.VOID),"commission_amount_toman"),
                          (period_rows.filter(status=CommissionEntry.Status.VOID),"settled_amount_toman")]:
        for item in source.order_by().annotate(day=TruncDate("created_at",tzinfo=timezone.get_current_timezone())).values("day").annotate(amount=Sum(field)):
            values[item["day"]] = values.get(item["day"],0)+item["amount"]
    count = (last-first).days+1
    amounts = [values.get(first+timedelta(days=i),0) for i in range(count)]
    low,high = min(0,min(amounts)),max(0,max(amounts))
    scale = max(high-low,1)
    zero_y = round(12+96*high/scale,2)
    points = []
    for i, amount in enumerate(amounts):
        day = first+timedelta(days=i)
        points.append({"x":round(16+568*i/max(count-1,1),2),"y":round(12+96*(high-amount)/scale,2),
                       "amount":amount,"day":to_jalali(day)})
    line = " ".join(f"{p['x']},{p['y']}" for p in points)
    area = f"16,{zero_y} {line} {points[-1]['x']},{zero_y}"
    labels = [points[i] for i in sorted({0,(count-1)//2,count-1})]
    tab = "settlements" if request.GET.get("tab") == "settlements" else "entries"
    q = request.GET.get("q","").strip()[:100]
    status = request.GET.get("status","")
    service = _positive_id(request.GET.get("service",""))
    service_options = ledger.exclude(appointment__isnull=True).order_by("appointment__service__name","appointment__service_id").values_list("appointment__service_id","appointment__service__name").distinct()
    rows = period_rows.select_related("appointment__service")
    if q:
        rows = rows.filter(appointment__service__name__icontains=q)
    if service:
        rows = rows.filter(appointment__service_id=service)
    if status == "partial":
        rows = rows.filter(status=CommissionEntry.Status.RECOGNIZED, settled_amount_toman__gt=0)
    elif status in ("recognized","settled","void"):
        rows = rows.filter(status=status)
        if status == "recognized":
            rows = rows.filter(settled_amount_toman=0)
    else:
        status = ""
    page = Paginator(period_cash.order_by("-settled_at","-pk") if tab=="settlements" else rows.order_by("-created_at","-pk"),6).get_page(request.GET.get("page"))
    params = {"period":period,"tab":tab,"q":q,"status":status,"service":service or "",
              "from":to_jalali(first),"to":to_jalali(last)}
    query = urlencode(params)
    close_query = urlencode(dict(params,page=page.number))
    detail = None
    if "detail" in request.GET:
        pk = _positive_id(request.GET.get("detail",""))
        detail = get_object_or_404(ledger.select_related("appointment__service"),pk=pk)
        snapshot = detail.rule_snapshot or {}
        rate = snapshot.get("percent") or snapshot.get("default_percent")
        detail_data = {"row":detail,"rate":rate,"fixed":snapshot.get("fixed_amount_toman"),
                       "mode":snapshot.get("mode"),"amount":ledger_amount(detail),
                       "remaining":detail.commission_amount_toman-detail.settled_amount_toman if detail.status==CommissionEntry.Status.RECOGNIZED else 0}
    else:
        detail_data = None
    return render(request,"dashboard/specialist_finance.html",{
        "earned":earned,"paid":paid,"outstanding":outstanding,"credit":credit,
        "settled_percent":round(100*paid/(paid+outstanding)) if paid+outstanding>0 and not credit else None,
        "period":period,"first":first,"last":last,"period_total":sum(amounts),
        "period_paid":period_cash.aggregate(n=Sum("amount_toman"))["n"] or 0,
        "points":points,"line":line,"area":area,"zero_y":zero_y,"low":low,"high":high,"labels":labels,
        "tab":tab,"q":q,"status":status,"service":service,"services":service_options,
        "page":page,"query":query,"close_query":close_query,"detail":detail_data,
        "tabs":[{"key":key,"label":label,"query":urlencode(dict(params,tab=key))} for key,label in [("entries","ریز پورسانت‌ها"),("settlements","سوابق تسویه‌ها")]],
    })
