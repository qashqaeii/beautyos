"""Manual, auditable cash expense ledger; no automated charges."""
from datetime import timedelta
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Sum
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformExpense
from apps.core.utils.dates import parse_jalali_date


class ExpenseForm(forms.ModelForm):
    paid_on = forms.CharField(label="تاریخ پرداخت شمسی", help_text="نمونه: ۱۴۰۵/۰۹/۱۱", max_length=10)

    class Meta:
        model = PlatformExpense
        fields = ("title", "category", "amount_toman", "paid_on", "recurring", "reference", "note")
        labels = {"title": "عنوان هزینه", "category": "دسته", "amount_toman": "مبلغ پرداختی (تومان)",
                  "recurring": "هزینه دوره‌ای", "reference": "شماره سند یا مرجع", "note": "توضیحات"}
        widgets = {"note": forms.Textarea(attrs={"rows": 2})}

    def clean_paid_on(self):
        try:
            day = parse_jalali_date(self.cleaned_data["paid_on"].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
        except (ValueError, TypeError):
            day = None
        if not day or day > timezone.localdate():
            raise forms.ValidationError("تاریخ شمسی معتبر و غیرآینده وارد کنید.")
        return day

    def clean_amount_toman(self):
        value = self.cleaned_data["amount_toman"]
        if value <= 0:
            raise forms.ValidationError("مبلغ باید مثبت باشد.")
        return value


def expense_summary(*, days=30, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    qs = PlatformExpense.objects.filter(voided_at__isnull=True, paid_on__gte=today-timedelta(days=days-1), paid_on__lte=today)
    return {"total": qs.aggregate(total=Sum("amount_toman"))["total"] or 0,
            "count": qs.count(),
            "categories": list(qs.order_by().values("category").annotate(total=Sum("amount_toman"), count=Count("pk")).order_by("-total", "category"))}


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    from apps.core.utils.dates import to_jalali
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in {"7", "30", "90"} else 30
    form = ExpenseForm(request.POST if request.method == "POST" else None, initial={"paid_on": to_jalali(timezone.localdate())})
    if request.method == "POST" and form.is_valid():
        expense = form.save(commit=False)
        expense.recorded_by = request.user
        expense.save()
        return redirect("platform_admin:platform_expenses")
    qs = PlatformExpense.objects.select_related("recorded_by", "voided_by")
    category = request.GET.get("category", "")
    choices = dict(PlatformExpense._meta.get_field("category").choices)
    if category in choices:
        qs = qs.filter(category=category)
    else:
        category = ""
    summary = expense_summary(days=days)
    for row in summary["categories"]:
        row["label"] = choices[row["category"]]
    return render(request, "platform_admin/platform_expenses.html", {
        "form": form, "summary": summary, "days": days, "category": category,
        "categories": choices.items(), "page": Paginator(qs, 25).get_page(request.GET.get("page")),
    })


@platform_required
@require_POST
@transaction.atomic
def void_expense(request, pk):
    expense = get_object_or_404(PlatformExpense.objects.select_for_update(), pk=pk)
    if expense.voided_at:
        return redirect("platform_admin:platform_expenses")
    reason = request.POST.get("reason", "").strip()
    if not 5 <= len(reason) <= 300:
        return HttpResponseBadRequest("دلیل ابطال باید ۵ تا ۳۰۰ نویسه باشد.")
    expense.voided_at = timezone.now()
    expense.voided_by = request.user
    expense.void_reason = reason
    expense.save(update_fields=["voided_at", "voided_by", "void_reason", "updated_at"])
    return redirect("platform_admin:platform_expenses")
