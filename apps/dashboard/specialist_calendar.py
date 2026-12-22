"""Private cross-salon calendar. No customer details from other tenants."""
from datetime import date, timedelta
from django import forms
from django.core.exceptions import ValidationError
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.dashboard.role_services import day_bounds
from apps.staff.busy_time import create_busy_time, remove_busy_time
from apps.staff.identity import specialist_profile_ids
from apps.staff.models import SpecialistBusyTime


class BusyForm(forms.Form):
    start = forms.DateTimeField(label="شروع", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    end = forms.DateTimeField(label="پایان", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    note = forms.CharField(label="یادداشت شخصی", max_length=250, required=False)


def render_calendar(request, profile):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    today = timezone.localdate()
    try:
        day = date.fromisoformat(request.GET.get("day", today.isoformat()))
        if abs((day - today).days) > 366:
            day = today
    except ValueError:
        day = today
    form = BusyForm()
    error = ""
    if request.method == "POST":
        try:
            if request.POST.get("action") == "block":
                form = BusyForm(request.POST)
                if form.is_valid():
                    create_busy_time(actor=request.user, **form.cleaned_data)
                    return redirect(request.path + "?day=" + day.isoformat())
            elif request.POST.get("action") == "remove":
                raw = request.POST.get("block_id", "")
                if not raw.isascii() or not raw.isdigit() or len(raw) > 18:
                    raise ValidationError("شناسه معتبر نیست.")
                remove_busy_time(actor=request.user, block_id=int(raw))
                return redirect(request.path + "?day=" + day.isoformat())
            else:
                raise ValidationError("عملیات معتبر نیست.")
        except ValidationError as exc:
            error = " ".join(exc.messages)
    start, end = day_bounds(day)
    appointments = Appointment.objects.filter(
        staff_id__in=specialist_profile_ids(profile), start_at__lt=end, end_at__gt=start,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED],
    ).select_related("salon").order_by("start_at", "pk")
    rows = [{"start": a.start_at, "end": a.end_at, "title": a.salon.name, "status": a.get_status_display()} for a in appointments]
    for b in SpecialistBusyTime.objects.filter(user=request.user, start_at__lt=end, end_at__gt=start):
        rows.append({"start": b.start_at, "end": b.end_at, "title": b.note or "زمان شخصی", "block_id": b.pk})
    rows.sort(key=lambda row: row["start"])
    return render(request, "dashboard/specialist_calendar.html", {
        "profile": profile, "day": day, "previous": day-timedelta(days=1), "next": day+timedelta(days=1),
        "rows": rows, "form": form, "error": error,
    })
