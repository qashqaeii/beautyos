"""Private cross-salon calendar. No customer details from other tenants."""
from datetime import date, timedelta
from django import forms
from django.core.exceptions import ValidationError
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.dashboard.role_services import day_bounds
from apps.staff.busy_time import create_busy_time, remove_busy_time
from apps.staff.models import SpecialistCustomer, SpecialistService, SpecialistLocation
from apps.dashboard.specialist_agenda import agenda_scope, agenda_rows, agenda_counts
from apps.staff import personal_booking


class BusyForm(forms.Form):
    start = forms.DateTimeField(label="شروع", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    end = forms.DateTimeField(label="پایان", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))
    note = forms.CharField(label="یادداشت شخصی", max_length=250, required=False)


class PersonalBookingForm(forms.Form):
    customer = forms.ModelChoiceField(label="مشتری", queryset=SpecialistCustomer.objects.none())
    service = forms.ModelChoiceField(label="خدمت", queryset=SpecialistService.objects.none())
    location = forms.ModelChoiceField(label="محل فعالیت", queryset=SpecialistLocation.objects.none())
    start = forms.DateTimeField(label="تاریخ و ساعت شروع", widget=forms.DateTimeInput(attrs={"type": "datetime-local"}))

    def __init__(self, actor, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field, model, label in (("customer", SpecialistCustomer, "full_name"), ("service", SpecialistService, "name"), ("location", SpecialistLocation, "name")):
            self.fields[field].queryset = model.objects.filter(user=actor, is_active=True)
            self.fields[field].label_from_instance = lambda obj, attr=label: getattr(obj, attr)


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
    form = BusyForm(auto_id="id_busy_%s")
    booking_form = PersonalBookingForm(request.user, auto_id="id_booking_%s")
    booking_open = request.GET.get("book") == "1"
    block_open = not booking_open and request.GET.get("block") == "1"
    error = ""
    if request.method == "POST":
        booking_open = request.POST.get("action") == "book"
        block_open = request.POST.get("action") == "block"
        try:
            if request.POST.get("action") == "book":
                booking_open = True
                booking_form = PersonalBookingForm(request.user, request.POST, auto_id="id_booking_%s")
                if booking_form.is_valid():
                    data = booking_form.cleaned_data
                    row = personal_booking.book(actor=request.user, customer_id=data["customer"].pk, service_id=data["service"].pk, location_id=data["location"].pk, start=data["start"])
                    return redirect(request.path + "?day=" + timezone.localtime(row.start_at).date().isoformat())
            elif request.POST.get("action") == "cancel":
                raw = request.POST.get("appointment_id", "")
                if not raw.isascii() or not raw.isdigit() or len(raw) > 18:
                    raise ValidationError("شناسه معتبر نیست.")
                personal_booking.cancel(actor=request.user, appointment_id=int(raw))
                return redirect(request.path + "?day=" + day.isoformat())
            elif request.POST.get("action") == "block":
                form = BusyForm(request.POST, auto_id="id_busy_%s")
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
    scope = agenda_scope(request.user, request.GET.get("location", ""))
    rows = agenda_rows(request.user, start, end, scope)
    counts = agenda_counts(rows)
    return render(request, "dashboard/specialist_calendar.html", {
        "specialist_layout": "layouts/independent_specialist.html" if profile is None else "layouts/app_shell.html", "profile": profile, "day": day, "previous": day-timedelta(days=1), "next": day+timedelta(days=1),
        "rows": rows, "counts": counts, "location_options": scope["options"], "selected_location": scope["selected"], "form": form, "error": error, "booking_form": booking_form, "booking_open": booking_open, "block_open": block_open,
    })
