"""Jalali recurring obligations; cash is recorded only by explicit confirmation."""
from datetime import timedelta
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
    expected_toman = forms.IntegerField(min_value=1, max_value=9223372036854775807, label="مبلغ برآوردی (تومان)")
    interval_months = forms.IntegerField(min_value=1, max_value=12, initial=1, label="فاصله تکرار به ماه شمسی")
    next_due = forms.CharField(max_length=10, label="اولین سررسید شمسی")
    def clean_next_due(self):
        try:
            return parse_jalali_date(self.cleaned_data["next_due"])
        except (ValueError, OverflowError) as exc:
            raise forms.ValidationError("تاریخ نامعتبر است.") from exc


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    today = timezone.localdate()
    form = ScheduleForm(request.POST if request.method == "POST" else None, initial={"next_due": to_jalali(today)})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        PlatformExpenseSchedule.objects.create(**data, anchor_day=jdatetime.date.fromgregorian(date=data["next_due"]).day, created_by=request.user)
        return redirect("platform_admin:expense_schedules")
    qs = PlatformExpenseSchedule.objects.all()
    active = qs.filter(is_active=True)
    return render(request, "platform_admin/expense_schedules.html", {"form": form,
        "page": Paginator(qs.order_by("-is_active", "next_due", "pk"), 25).get_page(request.GET.get("page")),
        "overdue": active.filter(next_due__lte=today).count(),
        "upcoming": active.filter(next_due__gt=today, next_due__lte=today+timedelta(days=30)).count(), "today": today})


@platform_required
@require_POST
@transaction.atomic
def pay(request, pk):
    schedule = get_object_or_404(PlatformExpenseSchedule.objects.select_for_update(), pk=pk)
    if not schedule.is_active or request.POST.get("due") != schedule.next_due.isoformat():
        return HttpResponseBadRequest("سررسید تغییر کرده یا برنامه متوقف است.")
    try:
        amount = int(request.POST.get("amount", ""))
        paid_on = parse_jalali_date(request.POST.get("paid_on", ""))
    except (ValueError, OverflowError):
        return HttpResponseBadRequest("مبلغ یا تاریخ نامعتبر است.")
    reference = request.POST.get("reference", "").strip()
    if not 0 < amount <= 9223372036854775807 or paid_on > timezone.localdate() or not reference or len(reference)>120 or request.POST.get("confirmed") != "on":
        return HttpResponseBadRequest("پرداخت واقعی، تاریخ و مرجع معتبر الزامی است.")
    expense = PlatformExpense.objects.create(title=schedule.title, category=schedule.category,
        amount_toman=amount, paid_on=paid_on, reference=reference, recurring=True, recorded_by=request.user)
    PlatformScheduledPayment.objects.create(schedule=schedule, due_on=schedule.next_due, expense=expense)
    schedule.next_due = next_due_date(schedule.next_due, schedule.interval_months, schedule.anchor_day)
    schedule.save(update_fields=["next_due", "updated_at"])
    return redirect("platform_admin:expense_schedules")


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
    return redirect("platform_admin:expense_schedules")
