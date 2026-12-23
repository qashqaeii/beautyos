"""The shared specialist timeline is private, complete, and does not double-count."""
from datetime import datetime, time, timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.dashboard.role_services import day_bounds
from apps.dashboard.specialist_agenda import agenda_counts, agenda_rows, agenda_scope, dashboard_agenda
from apps.dashboard.specialist_overview import build_overview
from apps.salons.models import Salon, SalonMembership
from apps.services.models import Service
from apps.staff.models import (
    GuestProvider, GuestVisit, SpecialistBusyTime, SpecialistCustomer,
    SpecialistGuestLink, SpecialistLocation, SpecialistPersonalAppointment,
    SpecialistService, StaffProfile, StaffTimeOff,
)


@pytest.fixture
def agenda_fixture(salon, salon_b):
    user = User.objects.create_user(phone="+989121115590")
    foreign_user = User.objects.create_user(phone="+989121115591")
    start = (timezone.localtime()+timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
    day = start.date()

    def formal(venue, actor, active=True):
        membership = SalonMembership.objects.create(
            salon=venue, user=actor, role=SalonMembership.Role.SPECIALIST, is_active=active,
        )
        return StaffProfile.objects.create(salon=venue, membership=membership)

    def appointment(venue, profile, offset, tag):
        customer = Customer.objects.create(salon=venue, full_name="مشتری محرمانه " + tag,
            phone="+989121115592")
        service = Service.objects.create(salon=venue, name="خدمت محرمانه " + tag,
            duration_minutes=30, price_toman=1000)
        left = start+timedelta(minutes=offset)
        return Appointment.objects.create(salon=venue, staff=profile, customer=customer,
            service=service, start_at=left, end_at=left+timedelta(minutes=30),
            status=Appointment.Status.CONFIRMED)

    own = formal(salon, user)
    appointment(salon, own, 30, "رسمی")
    guest = GuestProvider.objects.create(salon=salon_b, name="همکار")
    SpecialistGuestLink.objects.create(guest=guest, user=user,
        salon_accepted_at=timezone.now(), specialist_accepted_at=timezone.now())
    visitor = StaffProfile.objects.create(salon=salon_b, guest=guest)
    appointment(salon_b, visitor, 180, "مهمان")
    GuestVisit.objects.create(salon=salon_b, guest=guest, day=day, start_time=time(11),
        end_time=time(13), mode="percent", amount=30)
    for i, state in enumerate(("pending", "revoked", "inactive", "foreign")):
        venue = Salon.objects.create(name="سالن پنهان " + state, city="تهران")
        if state in ("pending", "revoked"):
            provider = GuestProvider.objects.create(salon=venue, name="همکار دیگر")
            SpecialistGuestLink.objects.create(guest=provider, user=user, salon_accepted_at=timezone.now(),
                specialist_accepted_at=timezone.now() if state == "revoked" else None,
                revoked_at=timezone.now() if state == "revoked" else None)
            profile = StaffProfile.objects.create(salon=venue, guest=provider)
            GuestVisit.objects.create(salon=venue, guest=provider, day=day,
                start_time=time(11), end_time=time(13), mode="percent", amount=30)
        else:
            profile = formal(venue, foreign_user if state == "foreign" else user, active=state != "inactive")
        appointment(venue, profile, 30+i*10, state)
    StaffTimeOff.objects.create(salon=salon, staff=own, start_date=day, end_date=day,
                                     start_time=time(15), end_time=time(16))
    location = SpecialistLocation.objects.create(user=user, name="محل سیار", kind="mobile")
    customer = SpecialistCustomer.objects.create(user=user, full_name="مشتری شخصی")
    service = SpecialistService.objects.create(user=user, name="خدمت شخصی", duration_minutes=30)
    personal_start = start+timedelta(hours=5)
    block = SpecialistBusyTime.objects.create(user=user, start_at=personal_start,
        end_at=personal_start+timedelta(minutes=30), note="نوبت شخصی")
    SpecialistPersonalAppointment.objects.create(user=user, customer=customer, service=service,
        location=location, busy_time=block, start_at=block.start_at, end_at=block.end_at, price_toman=1000)
    SpecialistBusyTime.objects.create(user=user, start_at=start+timedelta(hours=8),
        end_at=start+timedelta(hours=9), note="برنامه خصوصی")
    return user, foreign_user, own, location, day


@pytest.mark.django_db
def test_unified_agenda_counts_presence_separately_and_preserves_privacy(agenda_fixture):
    user, foreign_user, profile, location, day = agenda_fixture
    start, end = day_bounds(day)
    scope = agenda_scope(user)
    rows = agenda_rows(user, start, end, scope)
    assert agenda_counts(rows) == {"salon": 2, "personal": 1, "blocked": 1, "presence": 1, "leave": 1}
    assert scope["formal_count"] == 1 and scope["guest_count"] == 1
    assert scope["pending_count"] == 1
    assert "مشتری شخصی" in str(rows)
    assert "سالن پنهان" not in str(rows) and "مشتری محرمانه" not in str(rows)
    assert "خدمت محرمانه" not in str(rows)
    assert {r["collaboration"] for r in rows if r["kind"] == "salon"} == {"رسمی", "مهمان"}
    with pytest.raises(PermissionDenied):
        agenda_rows(foreign_user, start, end, scope)
    # Both workspaces must use the same totals.
    own = build_overview(user, profile, start, end)
    independent = dashboard_agenda(user, day, independent=True)
    assert own["counts"] == independent["counts"]
    assert own["rows"] == independent["rows"]


@pytest.mark.django_db
def test_location_filter_is_account_scoped(agenda_fixture):
    user, _, profile, location, day = agenda_fixture
    start, end = day_bounds(day)
    scope = agenda_scope(user, str(profile.salon_id))
    assert scope["selected"] == "salon:" + str(profile.salon_id)
    rows = agenda_rows(user, start, end, scope)
    assert agenda_counts(rows) == {"salon": 1, "personal": 0, "blocked": 0, "presence": 0, "leave": 1}
    personal = agenda_scope(user, "personal:" + str(location.pk))
    assert agenda_counts(agenda_rows(user, start, end, personal))["personal"] == 1
    hidden = Salon.objects.get(name="سالن پنهان foreign")
    invalid = agenda_scope(user, "salon:" + str(hidden.pk))
    assert invalid["selected"] == ""
    assert "سالن پنهان" not in str(agenda_rows(user, start, end, invalid))


@pytest.mark.django_db
def test_unified_home_and_calendar_render_for_own_account(client, agenda_fixture, salon):
    user, _, profile, location, day = agenda_fixture
    client.force_login(user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    for url in (reverse("independent_specialist"), reverse("dashboard:specialist_workspace")):
        response = client.get(url)
        assert response.status_code == 200
        assert "برنامه یکپارچه من" in response.content.decode()
        assert "سالن پنهان" not in response.content.decode()
    response = client.get(reverse("independent_specialist_section", kwargs={"section": "calendar"}),
        {"day": day.isoformat(), "location": "personal:" + str(location.pk)})
    assert response.status_code == 200
    assert response.context["counts"]["personal"] == 1
    assert response.context["counts"]["salon"] == 0


@pytest.mark.django_db
def test_calendar_dialog_errors_reopen_only_the_submitted_form(client, agenda_fixture):
    user, _, _, _, day = agenda_fixture
    client.force_login(user)
    url = reverse("independent_specialist_section", kwargs={"section": "calendar"})
    before = SpecialistBusyTime.objects.filter(user=user).count()
    response = client.get(url, {"day": day.isoformat(), "book": "1"})
    assert response.context["booking_open"] and not response.context["block_open"]
    response = client.post(url + "?book=1", {"action": "block"})
    assert response.status_code == 200
    assert response.context["block_open"] and not response.context["booking_open"]
    assert response.context["form"].errors
    response = client.post(url + "?block=1", {"action": "book"})
    assert response.status_code == 200
    assert response.context["booking_open"] and not response.context["block_open"]
    assert response.context["booking_form"].errors
    assert SpecialistBusyTime.objects.filter(user=user).count() == before


@pytest.mark.django_db
def test_calendar_jalali_dates_write_aware_local_time_and_validate_overlap(client, agenda_fixture):
    user, _, _, location, day = agenda_fixture
    client.force_login(user)
    url = reverse("independent_specialist_section", kwargs={"section": "calendar"})
    day = day + timedelta(days=3)
    iso = day.isoformat()
    payload = {"action": "block", "start_date": iso, "start_time": "09:30",
               "end_date": iso, "end_time": "10:00", "note": "زمان تست شمسی"}
    response = client.post(url, payload)
    assert response.status_code == 302
    block = SpecialistBusyTime.objects.get(user=user, note=payload["note"])
    assert timezone.localtime(block.start_at).date() == day
    assert timezone.localtime(block.start_at).time() == time(9, 30)
    assert timezone.localtime(block.end_at).time() == time(10)
    customer = SpecialistCustomer.objects.get(user=user)
    service = SpecialistService.objects.get(user=user)
    booking = {"action": "book", "customer": customer.pk, "service": service.pk,
               "location": location.pk, "start_date": iso, "start_time": "09:45"}
    denied = client.post(url, booking)
    assert denied.status_code == 200 and denied.context["booking_open"]
    assert denied.context["error"]
    booking["start_time"] = "14:00"
    response = client.post(url, booking)
    assert response.status_code == 302
    booked = SpecialistPersonalAppointment.objects.get(user=user, start_at=timezone.make_aware(datetime.combine(day, time(14))))
    assert timezone.localtime(booked.start_at).time() == time(14)
    invalid = client.post(url, {**payload, "start_date": "1408-99-99"})
    assert invalid.status_code == 200 and invalid.context["form"].errors
    invalid = client.post(url, {**payload, "end_time": "08:00"})
    assert invalid.status_code == 200 and "end_time" in invalid.context["form"].errors


def test_legacy_datetime_payload_and_split_field_priority():
    from apps.dashboard.specialist_calendar import BusyForm
    data = {"start": "2030-02-03T10:00", "end": "2030-02-03T10:30"}
    form = BusyForm(data)
    assert form.is_valid(), form.errors
    assert timezone.is_aware(form.cleaned_data["start"])
    assert timezone.localtime(form.cleaned_data["start"]).time() == time(10)
    invalid = BusyForm({**data, "start_date": "", "start_time": "10:00"})
    assert not invalid.is_valid()
    assert "start_date" in invalid.errors
