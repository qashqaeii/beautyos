"""HTTP regression coverage for the tenant-scoped appointment reschedule form."""
from datetime import time, timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import create_appointment
from apps.customers.models import Customer
from apps.services.models import Service
from apps.staff.models import StaffProfile, StaffWorkHours


def _client(user, salon):
    client = Client()
    client.force_login(user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    return client


@pytest.mark.django_db
def test_reschedule_post_updates_time_and_get_is_not_allowed(salon, owner_membership):
    profile, _ = StaffProfile.objects.get_or_create(
        salon=salon, membership=owner_membership,
        defaults={"display_name": "متخصص تست"},
    )
    service = Service.objects.create(
        salon=salon, name="خدمت جابه‌جایی فرم",
        duration_minutes=60, price_toman=1000,
    )
    profile.services.add(service)
    start = timezone.localtime(timezone.now() + timedelta(days=40)).replace(
        hour=10, minute=0, second=0, microsecond=0,
    )
    StaffWorkHours.objects.get_or_create(
        salon=salon, staff=profile,
        weekday=(start.date().weekday() + 2) % 7,
        defaults={"start_time": time(8), "end_time": time(20)},
    )
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری فرم", phone="+989121239891",
    )
    appointment = create_appointment(
        salon=salon, customer=customer, staff=profile,
        service=service, start=start,
    )
    client = _client(owner_membership.user, salon)
    url = reverse("appointments:reschedule", kwargs={"pk": appointment.pk})
    assert client.get(url).status_code == 405
    invalid = client.post(url, {"start_at": "invalid-date"})
    assert invalid.status_code == 302
    appointment.refresh_from_db()
    assert appointment.start_at == start
    impossible = client.post(url, {"start_at": "2035-02-31T10:00"})
    assert impossible.status_code == 302
    appointment.refresh_from_db()
    assert appointment.start_at == start

    new_start = start + timedelta(hours=2)
    response = client.post(url, {
        "reschedule_day": timezone.localtime(new_start).strftime("%Y-%m-%d"),
        "reschedule_time": timezone.localtime(new_start).strftime("%H:%M"),
    })
    assert response.status_code == 302
    appointment.refresh_from_db()
    assert appointment.start_at == new_start


@pytest.mark.django_db
def test_reschedule_cannot_access_appointment_from_another_salon(
    salon, salon_b, owner_membership,
):
    from apps.accounts.models import User
    from apps.salons.models import SalonMembership

    specialist = User.objects.create_user(phone="+989121239881")
    membership = SalonMembership.objects.create(
        salon=salon_b, user=specialist,
        role=SalonMembership.Role.SPECIALIST,
    )
    profile = StaffProfile.objects.create(salon=salon_b, membership=membership)
    service = Service.objects.create(
        salon=salon_b, name="خدمت سالن دیگر",
        duration_minutes=60, price_toman=1000,
    )
    profile.services.add(service)
    start = timezone.localtime(timezone.now() + timedelta(days=42)).replace(
        hour=11, minute=0, second=0, microsecond=0,
    )
    StaffWorkHours.objects.create(
        salon=salon_b, staff=profile,
        weekday=(start.date().weekday() + 2) % 7,
        start_time=time(8), end_time=time(20),
    )
    customer = Customer.objects.create(
        salon=salon_b, full_name="مشتری سالن دیگر", phone="+989121239882",
    )
    foreign = create_appointment(
        salon=salon_b, customer=customer, staff=profile,
        service=service, start=start,
    )
    foreign_id = foreign.pk
    client = _client(owner_membership.user, salon)
    response = client.post(
        reverse("appointments:reschedule", kwargs={"pk": foreign_id}),
        {"start_at": "2035-01-01T11:00"},
    )
    assert response.status_code == 404

    foreign.refresh_from_db()
    assert foreign.start_at == start


@pytest.mark.django_db
def test_specialist_without_update_permission_cannot_reschedule(salon, owner_membership):
    from apps.accounts.models import User
    from apps.salons.models import SalonMembership

    specialist = User.objects.create_user(phone="+989121239871")
    membership = SalonMembership.objects.create(
        salon=salon, user=specialist,
        role=SalonMembership.Role.SPECIALIST,
    )
    profile = StaffProfile.objects.create(salon=salon, membership=membership)
    service = Service.objects.create(
        salon=salon, name="خدمت تست مجوز",
        duration_minutes=60, price_toman=1000,
    )
    profile.services.add(service)
    start = timezone.localtime(timezone.now() + timedelta(days=43)).replace(
        hour=11, minute=0, second=0, microsecond=0,
    )
    StaffWorkHours.objects.create(
        salon=salon, staff=profile,
        weekday=(start.date().weekday() + 2) % 7,
        start_time=time(8), end_time=time(20),
    )
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری مجوز", phone="+989121239872",
    )
    appointment = create_appointment(
        salon=salon, customer=customer, staff=profile,
        service=service, start=start,
    )
    client = _client(specialist, salon)
    response = client.post(
        reverse("appointments:reschedule", kwargs={"pk": appointment.pk}),
        {"start_at": timezone.localtime(start + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")},
    )
    assert response.status_code == 403
    appointment.refresh_from_db()
    assert appointment.start_at == start
