"""Manual, auditable cash expense ledger; no automated charges."""
from datetime import date, timedelta
from urllib.parse import urlencode
from django.urls import reverse
from apps.core.widgets import JalaliDateWidget, GroupedTomanInput
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Sum, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformExpense
from apps.core.utils.dates import parse_jalali_date


class ExpenseForm(forms.ModelForm):
    paid_on = forms.CharField(label="تاریخ پرداخت شمسی", max_length=10, widget=JalaliDateWidget(attrs={"portal_target": "#sub-plan-dialog"}, max_iso="today"))

    class Meta:
        model = PlatformExpense
        fields = ("title", "category", "amount_toman", "paid_on", "recurring", "reference", "note")
        labels = {"title": "عنوان هزینه", "category": "دسته", "amount_toman": "مبلغ پرداختی (تومان)",
                  "recurring": "هزینه دوره‌ای", "reference": "شماره سند یا مرجع", "note": "توضیحات"}
        widgets = {"note": forms.Textarea(attrs={"rows": 2}), "amount_toman": GroupedTomanInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input-field")
            field.error_messages.update(required="این فیلد الزامی است.", invalid="مقدار معتبر وارد کنید.")

    def clean_paid_on(self):
        try:
            raw = self.cleaned_data["paid_on"].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
            day = date.fromisoformat(raw) if "-" in raw else parse_jalali_date(raw)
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
            "recurring": qs.filter(recurring=True).aggregate(total=Sum("amount_toman"))["total"] or 0,
            "categories": list(qs.order_by().values("category").annotate(total=Sum("amount_toman"), count=Count("pk")).order_by("-total", "category"))}


def ledger_query(request):
    raw = request.GET.get("days", "30")
    return {
        "days": raw if raw in ("7", "30", "90") else "30",
        "category": request.GET.get("category", "")[:20],
        "q": request.GET.get("q", "").strip()[:120],
        "state": request.GET.get("state", "") if request.GET.get("state") in ("valid", "void") else "",
        "kind": request.GET.get("kind", "") if request.GET.get("kind") in ("recurring", "single") else "",
        "scope": request.GET.get("scope", "") if request.GET.get("scope") == "all" else "",
    }


def ledger_redirect(request):
    return redirect(reverse("platform_admin:platform_expenses") + "?" + urlencode(ledger_query(request)))


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    filters = ledger_query(request)
    days = int(filters["days"])
    form = ExpenseForm(request.POST if request.method == "POST" else None, initial={"paid_on": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        expense = form.save(commit=False)
        expense.recorded_by = request.user
        if expense.reference and PlatformExpense.objects.filter(
            reference=expense.reference, title=expense.title, category=expense.category,
            amount_toman=expense.amount_toman, paid_on=expense.paid_on,
            voided_at__isnull=True,
        ).exists():
            form.add_error("reference", "سندی با همین مشخصات و مرجع ثبت شده است.")
        else:
            expense.save()
            return ledger_redirect(request)
    qs = PlatformExpense.objects.select_related("recorded_by", "voided_by")
    has_expenses = qs.exists()
    choices = dict(PlatformExpense._meta.get_field("category").choices)
    if filters["category"] in choices:
        qs = qs.filter(category=filters["category"])
    else:
        filters["category"] = ""
    if filters["scope"] != "all":
        today = timezone.localdate()
        qs = qs.filter(paid_on__range=(today-timedelta(days=days-1), today))
    if filters["q"]:
        qs = qs.filter(Q(title__icontains=filters["q"]) | Q(reference__icontains=filters["q"]))
    if filters["state"]:
        qs = qs.filter(voided_at__isnull=filters["state"] == "valid")
    if filters["kind"]:
        qs = qs.filter(recurring=filters["kind"] == "recurring")
    summary = expense_summary(days=days)
    palette = ("#a77b73", "#c6a478", "#819c90", "#a49bb5", "#788ea1", "#d9cbc5")
    offset = 0
    for i, row in enumerate(summary["categories"]):
        row["label"] = choices[row["category"]]
        row["share"] = float(row["total"] * 100 / summary["total"]) if summary["total"] else 0
        row["arc"] = row["share"]
        row["offset"] = -offset
        row["color"] = palette[i % len(palette)]
        offset += row["arc"]
    summary["single"] = summary["total"] - summary["recurring"]
    return render(request, "platform_admin/platform_expenses.html", {
        "form": form, "summary": summary, "days": days, **{k:v for k,v in filters.items() if k != "days"},
        "categories": choices.items(), "page": Paginator(qs, 25).get_page(request.GET.get("page")),
        "query": urlencode(filters), "period_query": urlencode({k:v for k,v in filters.items() if k != "days"}),
        "periods": (7, 30, 90), "has_expenses": has_expenses,
        "show_form": request.method == "POST" or request.GET.get("new") == "1",
        "filters_active": any(filters[k] for k in ("category","q","state","kind","scope")),
        "cards": [("مجموع هزینه‌ها", summary["total"], "wallet", "تومان"),
                  ("هزینه‌های دوره‌ای", summary["recurring"], "repeat", "تومان"),
                  ("هزینه‌های غیردوره‌ای", summary["single"], "receipt-text", "تومان"),
                  ("اسناد معتبر", summary["count"], "files", "سند")],
    })


@platform_required
@require_POST
@transaction.atomic
def void_expense(request, pk):
    expense = get_object_or_404(PlatformExpense.objects.select_for_update(), pk=pk)
    if expense.voided_at:
        return ledger_redirect(request)
    reason = request.POST.get("reason", "").strip()
    if not 5 <= len(reason) <= 300:
        return HttpResponseBadRequest("دلیل ابطال باید ۵ تا ۳۰۰ نویسه باشد.")
    expense.voided_at = timezone.now()
    expense.voided_by = request.user
    expense.void_reason = reason
    expense.save(update_fields=["voided_at", "voided_by", "void_reason", "updated_at"])
    return ledger_redirect(request)
