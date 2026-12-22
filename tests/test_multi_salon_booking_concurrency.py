"""Real PostgreSQL race: two salons booking the same authenticated specialist."""
from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta
from threading import Barrier

import pytest
from django.conf import settings
from django.db import connections
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import SchedulingError, create_appointment
from apps.customers.models import Customer
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.models import StaffProfile, StaffWorkHours


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif("postgresql" not in settings.DATABASES["default"]["ENGINE"], reason="Requires PostgreSQL row locks")
def test_two_salons_cannot_book_same_specialist_simultaneously(salon, salon_b):
    specialist = User.objects.create_user(phone="+989121239951")
    start = timezone.localtime(timezone.now() + timedelta(days=25)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    weekday = (start.date().weekday() + 2) % 7
    workplaces = []
    for index, workplace in enumerate((salon, salon_b)):
        membership = SalonMembership.objects.create(
            salon=workplace, user=specialist, role=SalonMembership.Role.SPECIALIST
        )
        profile = StaffProfile.objects.create(salon=workplace, membership=membership)
        service = Service.objects.create(
            salon=workplace, name=f"خدمت {index}", duration_minutes=60, price_toman=1000
        )
        profile.services.add(service)
        StaffWorkHours.objects.create(
            salon=workplace, staff=profile, weekday=weekday,
            start_time=time(8), end_time=time(20),
        )
        customer = Customer.objects.create(
            salon=workplace, full_name=f"مشتری {index}", phone=f"+98912123996{index}"
        )
        workplaces.append((workplace, customer, profile, service))

    barrier = Barrier(2)

    def book(workplace):
        connections.close_all()
        try:
            salon_obj, customer, profile, service = workplace
            barrier.wait(timeout=15)
            try:
                appointment = create_appointment(
                    salon=salon_obj, customer=customer, staff=profile,
                    service=service, start=start,
                )
                return ("created", appointment.pk)
            except SchedulingError as exc:
                return ("conflict", str(exc))
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, workplaces))
    assert sorted(item[0] for item in results) == ["conflict", "created"], results
    assert Appointment.objects.filter(
        staff__membership__user=specialist, start_at=start,
        status=Appointment.Status.CONFIRMED,
    ).count() == 1
    assert "تداخل" in next(item[1] for item in results if item[0] == "conflict")
