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
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.error_messages.update(required="تکمیل این فیلد الزامی است.", invalid="مقدار معتبر نیست.")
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
    previous_year, previous_month = add_jalali_months(year, month, -1)
    previous_budget = PlatformMonthlyBudget.objects.filter(jalali_year=previous_year, jalali_month=previous_month).first()
    initial = {field: getattr(budget, field) for field in BudgetForm.base_fields} if budget else {}
    if not budget and previous_budget and request.GET.get("copy") == "1":
        initial = {field: getattr(previous_budget, field) for field in BudgetForm.base_fields}
    form = BudgetForm(request.POST if request.method == "POST" else None, initial=initial)
    current = jalali_month_query_value(year, month)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            PlatformMonthlyBudget.objects.update_or_create(jalali_year=year, jalali_month=month,
                defaults={**form.cleaned_data, "updated_by": request.user})
        return redirect(reverse("platform_admin:platform_budget") + "?month=" + current)
    controls = budget_controls(report)
    history = PlatformMonthlyBudget.objects.order_by("-jalali_year", "-jalali_month")[:12]
    return render(request, "platform_admin/platform_budget.html", {
        **controls, "history": history, "year": year, "month_number": month,
        "months": [(i, name) for i, name in enumerate(JALALI_MONTH_NAMES_FA, 1)],
        "show_form": request.method == "POST" or request.GET.get("edit") == "1" or request.GET.get("copy") == "1",
        "can_copy": not budget and previous_budget is not None,
        **report, "form": form, "month": current,
        "label": f"{JALALI_MONTH_NAMES_FA[month-1]} {year}",
        "previous": jalali_month_query_value(*add_jalali_months(year, month, -1)),
        "next": jalali_month_query_value(*add_jalali_months(year, month, 1)),
    })


def budget_controls(report):
    """Presentation metrics; never treat an unset target as zero."""
    alerts = []
    elapsed = report["elapsed"]
    length = report["length"]
    pace = round(100 * elapsed / length, 1)
    rows = []
    for index, line in enumerate(report["lines"]):
        target, actual = line["target"], line["actual"]
        ratio = round(100 * actual / target, 1) if target is not None and target > 0 else None
        scale = max(abs(actual), abs(target or 0), 1)
        row = dict(line, ratio=ratio, width=max(0, min(100, ratio or 0)),
                   actual_width=100 * abs(actual) / scale,
                   target_width=100 * abs(target or 0) / scale)
        rows.append(row)
        if index and target is not None:
            if actual > target:
                alerts.append({"level": "danger", "text": line["label"] + ": عبور از سقف بودجه"})
            elif ratio is not None and ratio >= 90:
                alerts.append({"level": "warning", "text": line["label"] + ": مصرف حداقل ۹۰٪ بودجه"})
            elif ratio is not None and ratio >= 80:
                alerts.append({"level": "warning", "text": line["label"] + ": مصرف حداقل ۸۰٪ بودجه"})
            elif ratio is not None and 0 < elapsed < length and ratio > pace:
                alerts.append({"level": "warning", "text": line["label"] + ": مصرف بالاتر از سهم زمانی ماه"})
    if report["budget"] is None:
        alerts.append({"level": "neutral", "text": "بودجه این ماه هنوز تعریف نشده است."})
    forecast = report["forecast"]
    target = rows[0]["target"]
    scenarios = []
    if forecast and any(item["amount"] != 0 for item in forecast):
        for label, item in zip(("محافظه‌کارانه", "سناریوی پایه", "خوش‌بینانه"), forecast):
            scenarios.append(dict(item, label=label, ratio=round(100 * item["amount"] / target, 1) if target and target > 0 else None))
        if target and scenarios[1]["amount"] < target:
            alerts.append({"level": "warning", "text": "سناریوی پایه کمتر از هدف خالص دریافتی است."})
    return {"controls": rows, "alerts": alerts, "pace": pace, "scenarios": scenarios}
