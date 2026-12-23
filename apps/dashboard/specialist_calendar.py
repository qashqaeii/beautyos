"""Private cross-salon calendar. No customer details from other tenants."""
from datetime import date, datetime, timedelta
from django import forms
from django.core.exceptions import ValidationError
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.core.widgets import JalaliDateWidget
from apps.dashboard.role_services import day_bounds
from apps.staff.busy_time import create_busy_time, remove_busy_time
from apps.staff.models import SpecialistCustomer, SpecialistService, SpecialistLocation
from apps.dashboard.specialist_agenda import agenda_scope, agenda_rows, agenda_counts
from apps.staff import personal_booking


def _date_field(label, dialog):
    return forms.DateField(
        label=label, input_formats=["%Y-%m-%d"],
        widget=JalaliDateWidget(attrs={"portal_target": dialog}),
    )


def _time_field(label):
    return forms.TimeField(
        label=label,
        widget=forms.TimeInput(format="%H:%M", attrs={
            "type": "time", "step": "60", "class": "input-field", "dir": "ltr",
        }),
    )


class CalendarDateTimeForm(forms.Form):
    """Accept ISO dates selected by the shared Jalali widget and local clock times.

    The browser displays Jalali, but the server validates the ISO date and
    converts the wall clock to the configured Django timezone. Legacy
    datetime-local payloads remain accepted when split fields are absent.
    """
    datetime_pairs = ()

    def __init__(self, data=None, *args, **kwargs):
        if data is not None:
            data = data.copy()
            for name in self.datetime_pairs:
                date_name, time_name = name + "_date", name + "_time"
                if date_name in data or time_name in data or name not in data:
                    continue
                try:
                    stamp = forms.DateTimeField().clean(data.get(name))
                except ValidationError:
                    # A malformed legacy payload must remain invalid.
                    data[date_name], data[time_name] = data.get(name, ""), ""
                    continue
                if timezone.is_aware(stamp):
                    stamp = timezone.localtime(stamp)
                data[date_name] = stamp.date().isoformat()
                data[time_name] = stamp.time().isoformat()
        super().__init__(data, *args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        for name in self.datetime_pairs:
            day, clock = cleaned.get(name + "_date"), cleaned.get(name + "_time")
            if day is not None and clock is not None:
                try:
                    cleaned[name] = forms.DateTimeField().clean(datetime.combine(day, clock))
                except ValidationError as exc:
                    self.add_error(name + "_time", exc)
        return cleaned


class BusyForm(CalendarDateTimeForm):
    datetime_pairs = ("start", "end")
    start_date = _date_field("تاریخ شروع", "#ua-block")
    start_time = _time_field("ساعت شروع")
    end_date = _date_field("تاریخ پایان", "#ua-block")
    end_time = _time_field("ساعت پایان")
    note = forms.CharField(label="یادداشت شخصی", max_length=250, required=False)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("start") and cleaned.get("end") and cleaned["end"] <= cleaned["start"]:
            self.add_error("end_time", "زمان پایان باید بعد از زمان شروع باشد.")
        return cleaned


class PersonalBookingForm(CalendarDateTimeForm):
    datetime_pairs = ("start",)
    customer = forms.ModelChoiceField(label="مشتری", queryset=SpecialistCustomer.objects.none())
    service = forms.ModelChoiceField(label="خدمت", queryset=SpecialistService.objects.none())
    location = forms.ModelChoiceField(label="محل فعالیت", queryset=SpecialistLocation.objects.none())
    start_date = _date_field("تاریخ نوبت", "#ua-book")
    start_time = _time_field("ساعت شروع")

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
    form = BusyForm(auto_id="id_busy_%s", initial={"start_date": day, "end_date": day})
    booking_form = PersonalBookingForm(request.user, auto_id="id_booking_%s", initial={"start_date": day})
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
                    data = form.cleaned_data
                    block = create_busy_time(actor=request.user, start=data["start"], end=data["end"], note=data["note"])
                    return redirect(request.path + "?day=" + timezone.localtime(block.start_at).date().isoformat())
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
