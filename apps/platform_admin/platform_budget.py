"""Jalali monthly cash budgets and explicitly conditional run-rate scenarios."""
from decimal import Decimal, ROUND_HALF_UP
from django import forms
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.core.utils.dates import (
    parse_jalali_month_param, gregorian_bounds_for_jalali_month,
    add_jalali_months, jalali_month_query_value, JALALI_MONTH_NAMES_FA,
)
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformMonthlyBudget, PlatformSubscriptionOrder, PlatformExpense, PlatformRefund


class BudgetForm(forms.Form):
    receipts_target = forms.IntegerField(min_value=0, max_value=9223372036854775807, label="هدف خالص دریافتی (تومان)")
    expense_limit = forms.IntegerField(min_value=0, max_value=9223372036854775807, label="سقف کل هزینه (تومان)")
    marketing_limit = forms.IntegerField(min_value=0, max_value=9223372036854775807, label="سقف هزینه بازاریابی (تومان)")
    note = forms.CharField(max_length=300, required=False, label="توضیحات")
    def clean(self):
        data = super().clean()
        if "marketing_limit" in data and "expense_limit" in data and data["marketing_limit"] > data["expense_limit"]:
            self.add_error("marketing_limit", "بودجه بازاریابی بخشی از سقف کل هزینه است.")
        return data


def month_report(year, month, *, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    start, end = gregorian_bounds_for_jalali_month(year, month)
    cutoff = min(today, end)
    orders = PlatformSubscriptionOrder.objects.filter(status="verified",
        verified_at__date__gte=start, verified_at__date__lte=cutoff, verified_at__lte=now)
    expenses = PlatformExpense.objects.filter(voided_at__isnull=True, paid_on__range=(start, cutoff))
    refunds = PlatformRefund.objects.filter(refunded_on__range=(start, cutoff))
    total = lambda qs: qs.aggregate(total=Sum("amount_toman"))["total"] or 0
    gross, refunded, spent, marketing = total(orders), total(refunds), total(expenses), total(expenses.filter(category="marketing"))
    net = gross - refunded
    budget = PlatformMonthlyBudget.objects.filter(jalali_year=year, jalali_month=month).first()
    lines = []
    for label, actual, field, is_cost in (
        ("خالص دریافتی", net, "receipts_target", False),
        ("کل هزینه", spent, "expense_limit", True),
        ("بازاریابی", marketing, "marketing_limit", True),
    ):
        target = getattr(budget, field) if budget else None
        lines.append({"label": label, "actual": actual, "target": target,
                      "variance": (target-actual if is_cost else actual-target) if target is not None else None})
    elapsed = max(0, (cutoff-start).days+1)
    length = (end-start).days+1
    forecast = None
    # Exclude the partial current day; use completed local days only.
    if start <= today <= end and (today-start).days >= 7:
        completed = (today-start).days
        base = total(orders.filter(verified_at__date__lt=today)) - total(refunds.filter(refunded_on__lt=today))
        run_rate = Decimal(base)*length/completed
        forecast = [{"label": label, "amount": int((run_rate*factor).quantize(Decimal("1"), rounding=ROUND_HALF_UP))}
                    for label, factor in (("نرخ پایه × ۰٫۸", Decimal(".8")), ("نرخ پایه", Decimal("1")), ("نرخ پایه × ۱٫۲", Decimal("1.2")))]
        if run_rate < 0:
            forecast = None
    return {"budget": budget, "lines": lines, "gross": gross, "refunded": refunded,
            "net": net, "spent": spent, "marketing": marketing, "cash": net-spent,
            "elapsed": elapsed, "length": length, "forecast": forecast}


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    year, month = parse_jalali_month_param(request.GET.get("month"))
    report = month_report(year, month)
    budget = report["budget"]
    initial = {field: getattr(budget, field) for field in BudgetForm.base_fields} if budget else {}
    form = BudgetForm(request.POST if request.method == "POST" else None, initial=initial)
    current = jalali_month_query_value(year, month)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            PlatformMonthlyBudget.objects.update_or_create(jalali_year=year, jalali_month=month,
                defaults={**form.cleaned_data, "updated_by": request.user})
        return redirect(reverse("platform_admin:platform_budget") + "?month=" + current)
    return render(request, "platform_admin/platform_budget.html", {
        **report, "form": form, "month": current,
        "label": f"{JALALI_MONTH_NAMES_FA[month-1]} {year}",
        "previous": jalali_month_query_value(*add_jalali_months(year, month, -1)),
        "next": jalali_month_query_value(*add_jalali_months(year, month, 1)),
    })
