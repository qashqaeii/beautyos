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
from django.db.models import Q
from apps.staff.models import StaffProfile
from apps.staff.models import SpecialistBusyTime, SpecialistCustomer, SpecialistService, SpecialistLocation, SpecialistPersonalAppointment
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
    form = BusyForm()
    booking_form = PersonalBookingForm(request.user)
    booking_open = request.GET.get("book") == "1"
    error = ""
    if request.method == "POST":
        try:
            if request.POST.get("action") == "book":
                booking_open = True
                booking_form = PersonalBookingForm(request.user, request.POST)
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
    # Scope by the authenticated actor, not only the currently selected salon
    # profile. Inactive or revoked affiliations must not leak tenant schedules.
    owned_profiles = StaffProfile.objects.filter(
        is_active=True, is_deleted=False, salon__is_active=True,
    ).filter(
        Q(membership__user=request.user, membership__is_active=True) |
        Q(
            guest__is_active=True,
            guest__specialist_link__user=request.user,
            guest__specialist_link__specialist_accepted_at__isnull=False,
            guest__specialist_link__salon_accepted_at__isnull=False,
            guest__specialist_link__revoked_at__isnull=True,
        )
    ).values("pk")
    appointments = Appointment.objects.filter(
        staff_id__in=owned_profiles, start_at__lt=end, end_at__gt=start,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED],
    ).select_related("salon").order_by("start_at", "pk")
    # Salon appointments expose only the salon name and status in the
    # specialist-wide view, never cross-tenant customer or service data.
    rows = [
        {"start": a.start_at, "end": a.end_at, "title": a.salon.name,
         "status": a.get_status_display(), "kind": "salon"}
        for a in appointments
    ]
    personal = SpecialistPersonalAppointment.objects.filter(user=request.user, is_cancelled=False, start_at__lt=end, end_at__gt=start).select_related("customer", "service", "location")
    for a in personal:
        rows.append({"start": a.start_at, "end": a.end_at, "title": a.customer.full_name, "status": a.service.name + " · " + a.location.name, "appointment_id": a.pk, "kind": "personal"})
    for b in SpecialistBusyTime.objects.filter(user=request.user, start_at__lt=end, end_at__gt=start, specialistpersonalappointment__isnull=True):
        rows.append({"start": b.start_at, "end": b.end_at, "title": b.note or "زمان شخصی", "block_id": b.pk, "kind": "blocked"})
    rows.sort(key=lambda row: row["start"])
    counts = {kind: sum(row["kind"] == kind for row in rows) for kind in ("salon", "personal", "blocked")}
    return render(request, "dashboard/specialist_calendar.html", {
        "specialist_layout": "layouts/independent_specialist.html" if profile is None else "layouts/app_shell.html", "profile": profile, "day": day, "previous": day-timedelta(days=1), "next": day+timedelta(days=1),
        "rows": rows, "counts": counts, "form": form, "error": error, "booking_form": booking_form, "booking_open": booking_open,
    })
