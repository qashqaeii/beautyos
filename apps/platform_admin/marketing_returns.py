"""Lifetime observed cash return of explicitly attributed acquisition campaigns."""
from decimal import Decimal, ROUND_HALF_UP
from django import forms
from django.db import transaction, IntegrityError
from django.db.models import F, Sum, Count
from urllib.parse import urlencode
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import MarketingCampaign, CampaignExpenseLink, PlatformExpense, PlatformSubscriptionOrder, PlatformRefund


class LinkForm(forms.Form):
    campaign = forms.ModelChoiceField(queryset=MarketingCampaign.objects.all(), label="کمپین")
    expense = forms.ModelChoiceField(queryset=PlatformExpense.objects.none(), label="سند هزینه بازاریابی")
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["expense"].queryset = PlatformExpense.objects.filter(
            category="marketing", voided_at__isnull=True, campaign_link__isnull=True, paid_on__lte=timezone.localdate()).order_by("-paid_on", "-pk")
        self.fields["campaign"].empty_label = "انتخاب کمپین"
        self.fields["expense"].empty_label = "انتخاب سند هزینه"


def ratio(n,d,places="0.01"):
    return (Decimal(n)/Decimal(d)).quantize(Decimal(places), rounding=ROUND_HALF_UP) if d else None


def campaign_returns(now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    costs = PlatformExpense.objects.filter(category="marketing", voided_at__isnull=True, paid_on__lte=today)
    spends = {r["campaign_link__campaign_id"]: r for r in costs.filter(campaign_link__isnull=False).order_by().values(
        "campaign_link__campaign_id").annotate(spend=Sum("amount_toman"), records=Count("pk"))}
    orders = PlatformSubscriptionOrder.objects.filter(status="verified", verified_at__lte=now,
        verified_at__gte=F("salon__registration_attribution__created_at"))
    income = {r["salon__registration_attribution__campaign_id"]: r for r in orders.order_by().values(
        "salon__registration_attribution__campaign_id").annotate(gross=Sum("amount_toman"), buyers=Count("salon_id", distinct=True))}
    refunds = {r["order__salon__registration_attribution__campaign_id"]: r["total"] for r in
        PlatformRefund.objects.filter(order__in=orders, refunded_on__lte=today).order_by().values(
            "order__salon__registration_attribution__campaign_id").annotate(total=Sum("amount_toman"))}
    rows=[]
    for c in MarketingCampaign.objects.select_related("channel_ref"):
        spend=spends.get(c.pk,{}).get("spend",0)
        gross=income.get(c.pk,{}).get("gross",0)
        buyers=income.get(c.pk,{}).get("buyers",0)
        net=gross-refunds.get(c.pk,0)
        rows.append(dict(campaign=c, spend=spend, gross=gross, net=net, buyers=buyers,
            cac=ratio(spend,buyers,"1") if spend else None, roas=ratio(net,spend),
            cash_return=ratio((net-spend)*100,spend), variance=c.budget_toman-spend))
    return {"rows":rows, "unallocated":costs.filter(campaign_link__isnull=True).aggregate(total=Sum("amount_toman"))["total"] or 0}


@platform_required
@require_http_methods(["GET","POST"])
def dashboard(request):
    from django.core.paginator import Paginator
    form=LinkForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        try:
            with transaction.atomic():
                expense=PlatformExpense.objects.select_for_update().get(pk=form.cleaned_data["expense"].pk)
                if expense.voided_at or expense.category!="marketing" or expense.paid_on > timezone.localdate():
                    form.add_error("expense","سند معتبر نیست.")
                else:
                    CampaignExpenseLink.objects.create(expense=expense,campaign=form.cleaned_data["campaign"],recorded_by=request.user)
                    return redirect(request.path+"?tab=allocation")
        except IntegrityError:
            form.add_error("expense","سند قبلاً تخصیص داده شده است.")
    report=campaign_returns()
    rows=report["rows"]
    summary=aggregate_returns(rows)
    total_cost=summary["spend"]+report["unallocated"]
    summary["coverage"]=ratio(summary["spend"]*100,total_cost)
    channels={}
    for row in rows:
        c=row["campaign"]
        key=c.channel_ref_id
        if key not in channels:
            channels[key]={"name":c.channel_ref.name if key else "بدون کانال ساختاریافته","rows":[]}
        channels[key]["rows"].append(row)
    channel_rows=[dict(name=group["name"],**aggregate_returns(group["rows"])) for group in channels.values()]
    tab=request.GET.get("tab","overview")
    if tab not in ("overview","campaigns","channels","allocation"): tab="overview"
    q=request.GET.get("q","").strip()[:120]
    state=request.GET.get("state","")
    channel=request.GET.get("channel","")
    sort=request.GET.get("sort","spend")
    if sort not in ("spend","net","buyers","cac","cash_return","roas"): sort="spend"
    filtered=[r for r in rows if (not q or q.casefold() in r["campaign"].name.casefold()) and
        (not channel or str(r["campaign"].channel_ref_id or "none")==channel)]
    if state=="positive": filtered=[r for r in filtered if r["cash_return"] is not None and r["cash_return"]>0]
    elif state=="negative": filtered=[r for r in filtered if r["cash_return"] is not None and r["cash_return"]<0]
    elif state=="unknown": filtered=[r for r in filtered if r["cash_return"] is None]
    filtered.sort(key=lambda r:(r[sort] is not None,r[sort] if r[sort] is not None else 0),reverse=True)
    ranking=sorted((r for r in rows if r["cash_return"] is not None),key=lambda r:r["cash_return"],reverse=True)[:5]
    chart=sorted((r for r in rows if r["spend"] or r["net"]),key=lambda r:r["spend"],reverse=True)[:6]
    scale=max([1]+[max(r["spend"],abs(r["net"])) for r in chart])
    for r in chart:
        r["spend_width"]=100*r["spend"]/scale
        r["net_width"]=100*abs(r["net"])/scale
    costs=PlatformExpense.objects.filter(category="marketing",voided_at__isnull=True,paid_on__lte=timezone.localdate()).select_related("campaign_link__campaign").order_by("-paid_on","-pk")
    allocation_state=request.GET.get("allocation","unallocated")
    if allocation_state=="unallocated": costs=costs.filter(campaign_link__isnull=True)
    elif allocation_state=="allocated": costs=costs.filter(campaign_link__isnull=False)
    return render(request,"platform_admin/marketing_returns.html",{
        "form":form,"summary":summary,"unallocated":report["unallocated"],"total_cost":total_cost,
        "page":Paginator(filtered,25).get_page(request.GET.get("page")),
        "cost_page":Paginator(costs,25).get_page(request.GET.get("page")),
        "channels":channel_rows,"channel_choices":[(str(k or "none"),g["name"]) for k,g in channels.items()],
        "ranking":ranking,"chart":chart,"tab":tab,"q":q,"state":state,"channel":channel,"sort":sort,
        "allocation_state":allocation_state,"query":urlencode(dict(tab=tab,q=q,state=state,channel=channel,sort=sort,allocation=allocation_state)),
        "show_form":request.method=="POST" or request.GET.get("new")=="1",
    })


def aggregate_returns(rows):
    # Registration attribution belongs to one campaign per salon; sum distinct
    # campaign buyer counts only across these disjoint acquisition groups.
    spend=sum(r["spend"] for r in rows)
    net=sum(r["net"] for r in rows)
    buyers=sum(r["buyers"] for r in rows)
    return dict(spend=spend,net=net,buyers=buyers,cac=ratio(spend,buyers,"1") if spend else None,
                roas=ratio(net,spend),cash_return=ratio((net-spend)*100,spend))
