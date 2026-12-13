from datetime import timedelta

import pytest
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.dashboard.solo_insights import appointment_insights
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_appointment_insights_scope_and_status(salon, salon_b, owner_membership):
    now = timezone.localtime().replace(hour=10, minute=0, second=0, microsecond=0)
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    service = Service.objects.create(salon=salon, name="مانیکور", duration_minutes=30, price_toman=500000)
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115512")
    for offset, status in enumerate([Appointment.Status.COMPLETED, Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]):
        start = now + timedelta(minutes=30 * offset)
        Appointment.objects.create(salon=salon, staff=staff, service=service, customer=customer,
            start_at=start, end_at=start+timedelta(minutes=30), status=status, price_toman=500000)
    end = now + timedelta(hours=2)
    result = appointment_insights(salon=salon, start=now, end=end)
    assert result["totals"] == dict(scheduled=3, completed=1, cancelled=1, no_show=1, completed_booked_value=500000)
    assert result["services"][0]["booked_value"] == 500000
    assert result["hours"] == [{"hour": 10, "visits": 1, "booked_value": 500000}]
    assert appointment_insights(salon=salon_b, start=now, end=end)["totals"]["scheduled"] == 0
    assert appointment_insights(salon=salon, start=now-timedelta(hours=1), end=now)["totals"]["scheduled"] == 0
    with pytest.raises(ValueError):
        appointment_insights(salon=salon, start=end, end=now)
    with pytest.raises(ValueError):
        appointment_insights(salon=salon, start=now, end=now+timedelta(days=367))
