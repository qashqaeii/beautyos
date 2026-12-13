"""Superuser-only subscription credit evidence workspace; no financial writes."""
from django.core.paginator import Paginator
from apps.platform_admin.guards import platform_required
from django.db.models import Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from urllib.parse import urlencode
from apps.platform_admin.models import SalonSubscription
from apps.platform_admin.credit_reconciliation import reconcile_credit

STATUS = {"matched":"منطبق","reconstructable":"قابل بازسازی","review":"نیازمند بررسی","unpaid":"بدون پرداخت تأییدشده"}
REASONS = {"no_verified_orders":"سند پرداخت تأییدشده یافت نشد","history_count_mismatch":"تعداد رویدادها و خریدها منطبق نیست","subscription_not_current":"اشتراک فعلاً معتبر نیست","unproven_interval":"دوره پرداخت قابل اثبات نیست","end_mismatch":"مغایرت پایان اعتبار","ledger_mismatch":"مغایرت دفتر اعتبار","coverage_mismatch":"پوشش ناقص دوره‌ها","verified_contiguous_history":"زنجیره پرداخت و اعتبار منطبق است"}


def describe(sub, now):
    data=reconcile_credit(sub,now=now)
    return {"subscription":sub,**data,"status_label":STATUS[data["status"]],"reason_label":REASONS.get(data["reason"],"نیازمند بررسی")}


@platform_required
def workspace(request,tabs):
    # Called only through platform_required subscriptions view.
    if request.method!="GET":
        return HttpResponseNotAllowed(["GET"])
    now=timezone.now()
    q=request.GET.get("q","").strip()[:100]
    rows=SalonSubscription.objects.filter(plan__product_tier="solo").select_related("salon","plan").order_by("pk")
    if q:
        match=Q(salon__name__icontains=q)|Q(plan__name__icontains=q)
        number=q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
        if number.isascii() and number.isdigit() and len(number)<19:
            match|=Q(pk=int(number))
        rows=rows.filter(match)
    page=Paginator(rows,20).get_page(request.GET.get("page"))
    page.object_list=[describe(sub,now) for sub in page.object_list]
    detail=None
    raw=request.GET.get("detail","")
    if raw.isascii() and raw.isdigit() and len(raw)<19:
        detail=describe(get_object_or_404(rows,pk=int(raw)),now)
    query=urlencode({"tab":"credit","q":q})
    response=render(request,"platform_admin/subscriptions.html",{"tabs":tabs,"tab":"credit","page":page,"page_query":query,
        "credit_q":q,"credit_detail":detail,"credit_return":urlencode({"tab":"credit","q":q,"page":page.number})})
    response["Cache-Control"]="private, no-store"
    return response
