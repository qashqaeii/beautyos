"""Lifetime observed cash return of explicitly attributed acquisition campaigns."""
from decimal import Decimal, ROUND_HALF_UP
from django import forms
from django.db import transaction, IntegrityError
from django.db.models import F, Sum, Count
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
            category="marketing", voided_at__isnull=True, campaign_link__isnull=True)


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
    def ratio(n,d,places="0.01"):
        return (Decimal(n)/Decimal(d)).quantize(Decimal(places), rounding=ROUND_HALF_UP) if d else None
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
                if expense.voided_at or expense.category!="marketing":
                    form.add_error("expense","سند معتبر نیست.")
                else:
                    CampaignExpenseLink.objects.create(expense=expense,campaign=form.cleaned_data["campaign"],recorded_by=request.user)
                    return redirect("platform_admin:marketing_returns")
        except IntegrityError:
            form.add_error("expense","سند قبلاً تخصیص داده شده است.")
    report=campaign_returns()
    return render(request,"platform_admin/marketing_returns.html",{
        "form":form,"unallocated":report["unallocated"],"page":Paginator(report["rows"],25).get_page(request.GET.get("page"))})
