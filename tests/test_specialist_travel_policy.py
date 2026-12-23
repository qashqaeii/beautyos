"""Transition time is enforced in the booking engine and availability reads."""
from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta
from threading import Barrier

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import (
    SchedulingError, create_appointment, iter_day_slots, reschedule_appointment,
)
from apps.customers.models import Customer
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.busy_time import create_busy_time
from apps.staff.models import (
    StaffProfile, StaffWorkHours, SpecialistCustomer, SpecialistService,
    SpecialistLocation,
)
from apps.staff.personal_booking import book, cancel
from apps.staff.travel import save_travel_policy, travel_minutes_for


@pytest.fixture
def workplaces(salon, salon_b):
    user = User.objects.create_user(phone="+989121115550")
    start = (timezone.localtime() + timedelta(days=5)).replace(
        hour=10, minute=0, second=0, microsecond=0,
    )
    rows = []
    for index, venue in enumerate((salon, salon_b)):
        membership = SalonMembership.objects.create(
            salon=venue, user=user, role=SalonMembership.Role.SPECIALIST,
        )
        profile = StaffProfile.objects.create(salon=venue, membership=membership)
        service = Service.objects.create(
            salon=venue, name="خدمت تست", duration_minutes=30, price_toman=1000,
        )
        profile.services.add(service)
        StaffWorkHours.objects.create(
            salon=venue, staff=profile, weekday=(start.date().weekday() + 2) % 7,
            start_time=time(8), end_time=time(20),
        )
        customer = Customer.objects.create(
            salon=venue, full_name="مشتری تست", phone=f"+98912111555{index + 1}",
        )
        rows.append(dict(salon=venue, staff=profile, service=service, customer=customer))
    return user, start, rows


@pytest.mark.django_db
def test_travel_buffer_is_private_symmetric_and_boundary_is_allowed(workplaces):
    user, start, rows = workplaces
    assert travel_minutes_for(user.pk) == 0
    save_travel_policy(actor=user, minutes=30)
    first = create_appointment(**rows[0], start=start)
    for offset in (-45, 45):
        with pytest.raises(SchedulingError, match="رفت‌وآمد"):
            create_appointment(**rows[1], start=start + timedelta(minutes=offset))
    slots = list(iter_day_slots(rows[1]["staff"], start.date(), 30))
    assert start + timedelta(minutes=45) not in slots
    assert start + timedelta(minutes=60) in slots
    assert start - timedelta(minutes=60) in slots
    # Same salon needs no buffer as long as there is no other overlap.
    same = create_appointment(**rows[0], start=start + timedelta(minutes=30))
    same.cancel()
    second = create_appointment(**rows[1], start=start + timedelta(minutes=60))
    with pytest.raises(SchedulingError, match="رفت‌وآمد"):
        reschedule_appointment(
            salon=rows[1]["salon"], appointment_id=second.pk,
            start=start + timedelta(minutes=45),
        )
    second.refresh_from_db()
    assert second.start_at == start + timedelta(minutes=60)
    first.cancel()
    moved = reschedule_appointment(
        salon=rows[1]["salon"], appointment_id=second.pk,
        start=start + timedelta(minutes=45),
    )
    assert moved.start_at == start + timedelta(minutes=45)


@pytest.mark.django_db
def test_personal_location_requires_larger_buffer_in_both_directions(workplaces):
    user, start, rows = workplaces
    save_travel_policy(actor=user, minutes=15)
    location = SpecialistLocation.objects.create(
        user=user, name="محل خصوصی", kind="mobile", travel_minutes=45,
    )
    customer = SpecialistCustomer.objects.create(user=user, full_name="مشتری خصوصی")
    service = SpecialistService.objects.create(user=user, name="خدمت", duration_minutes=30)
    params = dict(actor=user, location_id=location.pk, customer_id=customer.pk, service_id=service.pk)
    first = create_appointment(**rows[0], start=start)
    with pytest.raises(ValidationError, match="رفت‌وآمد"):
        book(**params, start=start + timedelta(minutes=60))
    personal = book(**params, start=start + timedelta(minutes=75))
    # Personal -> salon must also honor the location's larger buffer.
    with pytest.raises(SchedulingError, match="رفت‌وآمد"):
        create_appointment(**rows[1], start=start + timedelta(minutes=135))
    next_personal = book(**params, start=start + timedelta(minutes=105))
    cancel(actor=user, appointment_id=next_personal.pk)
    cancel(actor=user, appointment_id=personal.pk)
    assert create_appointment(**rows[1], start=start + timedelta(minutes=60)).pk
    assert first.pk


@pytest.mark.django_db
def test_private_block_without_workplace_is_not_padded(workplaces):
    user, start, rows = workplaces
    save_travel_policy(actor=user, minutes=45)
    create_busy_time(actor=user, start=start, end=start + timedelta(minutes=30))
    assert create_appointment(**rows[0], start=start + timedelta(minutes=30)).pk
    with pytest.raises(ValidationError):
        save_travel_policy(actor=user, minutes=1441)
    assert travel_minutes_for(user.pk) == 45


@pytest.mark.django_db(transaction=True)
def test_concurrent_adjacent_cross_salon_bookings_require_travel_time(workplaces):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    user, start, rows = workplaces
    save_travel_policy(actor=user, minutes=30)
    barrier = Barrier(2)

    def worker(index):
        connections.close_all()
        try:
            barrier.wait(timeout=15)
            try:
                create_appointment(**rows[index], start=start + timedelta(minutes=30 * index))
                return "created"
            except SchedulingError as exc:
                assert "رفت‌وآمد" in str(exc)
                return "blocked"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, (0, 1)))
    assert sorted(results) == ["blocked", "created"]
    assert Appointment.objects.filter(staff__membership__user=user).count() == 1


@pytest.mark.django_db
def test_guest_calendar_reserves_transition_time(workplaces, owner_membership, settings):
    from types import SimpleNamespace
    from apps.platform_admin.models import SalonSubscription, SubscriptionPlan
    from apps.staff.collaboration import accept_guest_identity
    from apps.staff.guest_booking import prepare_guest_profile
    from apps.staff.guest_calendar import guest_calendar_context
    from apps.staff.models import GuestProvider, GuestVisit, SpecialistGuestLink

    settings.BEAUTYOS_GUEST_BOOKING_ENABLED = True
    user, start, rows = workplaces
    salon = owner_membership.salon
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-travel-calendar", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(
        salon=salon, plan=plan, status="active", starts_at=now,
        ends_at=now + timedelta(days=30),
    )
    guest = GuestProvider.objects.create(salon=salon, name="همکار مهمان")
    prepare_guest_profile(salon=salon, guest_id=guest.pk)
    link = SpecialistGuestLink.objects.create(
        guest=guest, user=user, salon_accepted_at=now,
    )
    accept_guest_identity(actor=user, link_id=link.pk)
    GuestVisit.objects.create(
        salon=salon, guest=guest, day=start.date(), start_time=time(10),
        end_time=time(13), mode="percent", amount=30,
    )
    save_travel_policy(actor=user, minutes=30)
    create_appointment(**rows[1], start=start)
    request = SimpleNamespace(salon=salon, membership=owner_membership)
    projection = guest_calendar_context(request, start.date(), start.date(), start.date())
    row = projection["guest_day_presence"][0]
    assert row["gaps"] == [(start + timedelta(hours=1), start + timedelta(hours=3))]
    assert row["free_minutes"] == 120
