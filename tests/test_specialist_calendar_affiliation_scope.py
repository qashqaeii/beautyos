"""Unified calendar must not disclose appointments from revoked guest links."""
from datetime import timedelta

import pytest
from django.test import RequestFactory
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.dashboard.specialist_calendar import render_calendar
from apps.services.models import Service
from apps.staff.models import GuestProvider, SpecialistGuestLink, StaffProfile


@pytest.mark.django_db
def test_calendar_only_shows_accepted_active_guest_affiliations(
    rf, salon, salon_b, monkeypatch,
):
    specialist = User.objects.create_user(phone="+989121239941")
    start = timezone.now() + timedelta(days=1)
    day = timezone.localtime(start).date()
    for index, (workplace, accepted) in enumerate(((salon, True), (salon_b, False))):
        guest = GuestProvider.objects.create(salon=workplace, name=f"مهمان {index}")
        SpecialistGuestLink.objects.create(
            guest=guest, user=specialist,
            salon_accepted_at=timezone.now(),
            specialist_accepted_at=timezone.now() if accepted else None,
        )
        staff = StaffProfile.objects.create(salon=workplace, guest=guest)
        customer = Customer.objects.create(
            salon=workplace, full_name=f"مشتری {index}",
            phone=f"+98912123995{index}",
        )
        service = Service.objects.create(
            salon=workplace, name=f"خدمت {index}",
            duration_minutes=30, price_toman=1000,
        )
        Appointment.objects.create(
            salon=workplace, staff=staff, customer=customer, service=service,
            start_at=start, end_at=start + timedelta(minutes=30),
            status=Appointment.Status.CONFIRMED,
        )
    request = rf.get("/specialist/calendar/", {"day": day.isoformat()})
    request.user = specialist
    captured = {}

    def fake_render(_request, _template, context):
        captured.update(context)
        return context

    monkeypatch.setattr("apps.dashboard.specialist_calendar.render", fake_render)
    render_calendar(request, None)
    assert captured["counts"]["salon"] == 1
    assert captured["rows"][0]["title"] == salon.name
    assert "مشتری" not in str(captured["rows"])
    link = SpecialistGuestLink.objects.get(guest__salon=salon)
    link.revoked_at = timezone.now()
    link.save(update_fields=["revoked_at"])
    captured.clear()
    render_calendar(request, None)
    assert captured["counts"]["salon"] == 0
