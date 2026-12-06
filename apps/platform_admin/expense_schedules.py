"""Jalali recurring obligations; cash is recorded only by explicit confirmation."""
from datetime import date, timedelta
from urllib.parse import urlencode
from django.urls import reverse
from django.db.models import Q
from apps.core.widgets import JalaliDateWidget, GroupedTomanInput
import jdatetime
from django import forms
from django.db import transaction
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from apps.core.utils.dates import parse_jalali_date, to_jalali, add_jalali_months, gregorian_bounds_for_jalali_month
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformExpense, PlatformExpenseSchedule, PlatformScheduledPayment


def next_due_date(day, interval, anchor):
    jd = jdatetime.date.fromgregorian(date=day)
    year, month = add_jalali_months(jd.year, jd.month, interval)
    first, last = gregorian_bounds_for_jalali_month(year, month)
    return first + timedelta(days=min(anchor, (last-first).days+1)-1)


class ScheduleForm(forms.Form):
    title = forms.CharField(max_length=180, label="عنوان")
    category = forms.ChoiceField(choices=PlatformExpense._meta.get_field("category").choices, label="دسته")
    expected_toman = forms.IntegerField(min_value=1, max_value=9223372036854775807, label="مبلغ برآوردی (تومان)", widget=GroupedTomanInput())
    interval_months = forms.IntegerField(min_value=1, max_value=12, initial=1, label="فاصله تکرار به ماه شمسی")
    next_due = forms.CharField(max_length=10, label="اولین سررسید شمسی", widget=JalaliDateWidget(attrs={"portal_target": "#sub-plan-dialog"}))
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input-field")
            field.error_messages.update(required="این فیلد الزامی است.", invalid="مقدار معتبر وارد کنید.")

    def clean_next_due(self):
        try:
            return parse_payment_date(self.cleaned_data["next_due"])
        except (ValueError, OverflowError) as exc:
            raise forms.ValidationError("تاریخ نامعتبر است.") from exc


def parse_payment_date(raw):
    raw = raw.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    return date.fromisoformat(raw) if "-" in raw else parse_jalali_date(raw)


def filters_for(request):
    state = request.GET.get("state", "")
    return {"q": request.GET.get("q", "").strip()[:120],
            "category": request.GET.get("category", "")[:40],
            "state": state if state in ("active", "paused", "overdue", "upcoming") else ""}


def back(request):
    return redirect(reverse("platform_admin:expense_schedules") + "?" + urlencode(filters_for(request)))


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    today = timezone.localdate()
    horizon = today + timedelta(days=30)
    filters = filters_for(request)
    form = ScheduleForm(request.POST if request.method == "POST" else None, initial={"next_due": today})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        PlatformExpenseSchedule.objects.create(**data, anchor_day=jdatetime.date.fromgregorian(date=data["next_due"]).day, created_by=request.user)
        return back(request)
    qs = PlatformExpenseSchedule.objects.all()
    has_schedules = qs.exists()
    active = qs.filter(is_active=True)
    overdue = active.filter(next_due__lte=today)
    upcoming = active.filter(next_due__gt=today, next_due__lte=horizon)
    # Only the next outstanding occurrence is counted; later dates depend on payment confirmation.
    expected = sum(upcoming.values_list("expected_toman", flat=True))
    cards = [("برنامه‌های فعال", active.count(), "repeat", "برنامه", "active"),
             ("سررسیدشده", overdue.count(), "clock", "برنامه", "overdue"),
             ("سررسید ۳۰ روز آینده", upcoming.count(), "calendar-days", "برنامه", "upcoming"),
             ("برآورد سررسیدهای پیش رو", expected, "wallet", "تومان", "upcoming")]
    preview = list(upcoming.order_by("next_due", "pk")[:5])
    categories = PlatformExpense._meta.get_field("category").choices
    if filters["category"] in dict(categories):
        qs = qs.filter(category=filters["category"])
    else:
        filters["category"] = ""
    if filters["q"]:
        qs = qs.filter(title__icontains=filters["q"])
    state = filters["state"]
    if state == "active":
        qs = qs.filter(is_active=True)
    elif state == "paused":
        qs = qs.filter(is_active=False)
    elif state == "overdue":
        qs = qs.filter(is_active=True, next_due__lte=today)
    elif state == "upcoming":
        qs = qs.filter(is_active=True, next_due__gt=today, next_due__lte=horizon)
    payment = None
    show_form = request.method == "POST" or request.GET.get("new") == "1"
    if not show_form and request.GET.get("pay"):
        try:
            payment = qs.filter(pk=request.GET["pay"], is_active=True).first()
        except (ValueError, TypeError, forms.ValidationError):
            pass
    payment_fields = None
    if payment:
        payment_fields = forms.Form(initial={"amount": payment.expected_toman, "paid_on": today})
        payment_fields.fields["amount"] = forms.IntegerField(label="مبلغ واقعی (تومان)", min_value=1, widget=GroupedTomanInput(attrs={"class":"input-field"}))
        payment_fields.fields["paid_on"] = forms.CharField(label="تاریخ پرداخت", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}, max_iso="today"))
        payment_fields.fields["reference"] = forms.CharField(label="مرجع پرداخت", max_length=120, widget=forms.TextInput(attrs={"class":"input-field"}))
    return render(request, "platform_admin/expense_schedules.html", {
        "form": form, "payment": payment, "payment_fields": payment_fields, "show_form": show_form,
        "page": Paginator(qs.order_by("-is_active", "next_due", "pk"), 25).get_page(request.GET.get("page")),
        "overdue": cards[1][1], "upcoming": cards[2][1], "today": today,
        "cards": cards, "preview": preview, "categories": categories, "has_schedules": has_schedules,
        "query": urlencode(filters), "base_query": urlencode({k: val for k, val in filters.items() if k != "state"}),
        **filters,
    })


@platform_required
@require_POST
@transaction.atomic
def pay(request, pk):
    schedule = get_object_or_404(PlatformExpenseSchedule.objects.select_for_update(), pk=pk)
    if not schedule.is_active or request.POST.get("due") != schedule.next_due.isoformat():
        return HttpResponseBadRequest("سررسید تغییر کرده یا برنامه متوقف است.")
    try:
        amount = forms.IntegerField().clean(GroupedTomanInput().value_from_datadict(request.POST, {}, "amount"))
        paid_on = parse_payment_date(request.POST.get("paid_on", ""))
    except (ValueError, OverflowError, forms.ValidationError):
        return HttpResponseBadRequest("مبلغ یا تاریخ نامعتبر است.")
    reference = request.POST.get("reference", "").strip()
    if not 0 < amount <= 9223372036854775807 or paid_on > timezone.localdate() or not reference or len(reference)>120 or request.POST.get("confirmed") != "on":
        return HttpResponseBadRequest("پرداخت واقعی، تاریخ و مرجع معتبر الزامی است.")
    expense = PlatformExpense.objects.create(title=schedule.title, category=schedule.category,
        amount_toman=amount, paid_on=paid_on, reference=reference, recurring=True, recorded_by=request.user)
    PlatformScheduledPayment.objects.create(schedule=schedule, due_on=schedule.next_due, expense=expense)
    schedule.next_due = next_due_date(schedule.next_due, schedule.interval_months, schedule.anchor_day)
    schedule.save(update_fields=["next_due", "updated_at"])
    return back(request)


@platform_required
@require_POST
@transaction.atomic
def pause(request, pk):
    schedule = get_object_or_404(PlatformExpenseSchedule.objects.select_for_update(), pk=pk)
    action = request.POST.get("action")
    if action not in ("pause", "resume"):
        return HttpResponseBadRequest("عملیات نامعتبر")
    schedule.is_active = action == "resume"
    schedule.save(update_fields=["is_active", "updated_at"])
    return back(request)
