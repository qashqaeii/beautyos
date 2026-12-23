"""Guest identity transitions must preserve the global booking invariant."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.appointments.services import scheduling
from apps.customers.models import Customer
from apps.platform_admin.models import SalonSubscription, SubscriptionPlan
from apps.services.models import Service
from apps.staff.busy_time import create_busy_time
from apps.staff.collaboration import accept_guest_identity, end_guest_identity
from apps.staff.guest_booking import prepare_guest_profile, solo_booking_profiles
from apps.staff.models import GuestProvider, GuestVisit, SpecialistGuestLink


@pytest.fixture
def guest_booking(salon, owner_membership, settings):
    settings.BEAUTYOS_GUEST_BOOKING_ENABLED = True
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(
        code="solo-guest-safety", name="Solo", product_tier="solo",
    )
    SalonSubscription.objects.create(
        salon=salon, plan=plan, status="active", starts_at=now,
        ends_at=now + timedelta(days=30),
    )
    specialist = User.objects.create_user(phone="+989121115519")
    guest = GuestProvider.objects.create(salon=salon, name="همکار مهمان")
    service = Service.objects.create(
        salon=salon, name="خدمت", duration_minutes=30, price_toman=1000,
    )
    guest.services.add(service)
    staff = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    start = (timezone.localtime() + timedelta(days=3)).replace(
        hour=10, minute=0, second=0, microsecond=0,
    )
    visit = GuestVisit.objects.create(
        salon=salon, guest=guest, day=start.date(), start_time=start.time(),
        end_time=(start + timedelta(hours=3)).time(), mode="percent", amount=30,
    )
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری تست", phone="+989121115520",
    )
    kwargs = dict(
        salon=salon, customer=customer, staff=staff, service=service,
        start=start, actor=owner_membership.user,
    )
    return specialist, guest, visit, kwargs


def invite(specialist, guest):
    return SpecialistGuestLink.objects.create(
        guest=guest, user=specialist, salon_accepted_at=timezone.now(),
    )


@pytest.mark.django_db
def test_pending_and_ended_guests_are_not_selectable(guest_booking, owner_membership):
    specialist, guest, _, kwargs = guest_booking
    def selectable():
        return solo_booking_profiles(kwargs["salon"], owner_membership).filter(
            pk=kwargs["staff"].pk,
        ).exists()
    assert selectable()  # Legacy, unlinked guest.
    link = invite(specialist, guest)
    assert not selectable()
    with pytest.raises(ValidationError):
        scheduling.create_appointment(**kwargs)
    accept_guest_identity(actor=specialist, link_id=link.pk)
    assert selectable()
    end_guest_identity(actor=specialist, link_id=link.pk)
    assert not selectable()
    with pytest.raises(ValidationError):
        scheduling.create_appointment(**kwargs)


@pytest.mark.django_db
def test_acceptance_does_not_import_an_overlapping_legacy_booking(guest_booking):
    specialist, guest, _, kwargs = guest_booking
    # A valid legacy booking predates the invitation.
    booking = scheduling.create_appointment(**kwargs)
    block = create_busy_time(
        actor=specialist, start=booking.start_at, end=booking.end_at,
        note="برنامه خصوصی",
    )
    link = invite(specialist, guest)
    with pytest.raises(ValidationError, match="تداخل"):
        accept_guest_identity(actor=specialist, link_id=link.pk)
    link.refresh_from_db()
    assert link.specialist_accepted_at is None
    assert Appointment.objects.filter(pk=booking.pk).exists()
    assert block.pk is not None
    booking.cancel()
    accept_guest_identity(actor=specialist, link_id=link.pk)
    link.refresh_from_db()
    assert link.is_confirmed


@pytest.mark.django_db
def test_owner_can_reschedule_guest_but_not_another_actor(guest_booking):
    specialist, guest, visit, kwargs = guest_booking
    link = invite(specialist, guest)
    accept_guest_identity(actor=specialist, link_id=link.pk)
    booking = scheduling.create_appointment(**kwargs)
    target = booking.start_at + timedelta(hours=1)
    reschedule = dict(
        salon=kwargs["salon"], appointment_id=booking.pk, start=target,
    )
    with pytest.raises(scheduling.SchedulingError, match="مالک"):
        scheduling.reschedule_appointment(**reschedule, actor=specialist)
    booking.refresh_from_db()
    assert booking.start_at == kwargs["start"]
    moved = scheduling.reschedule_appointment(**reschedule, actor=kwargs["actor"])
    assert moved.start_at == target
    assert moved.guest_visit_id == visit.pk
    block_start = target + timedelta(hours=1)
    create_busy_time(actor=specialist, start=block_start,
                     end=block_start + timedelta(minutes=30))
    with pytest.raises(scheduling.SchedulingError, match="تداخل"):
        scheduling.reschedule_appointment(
            **{**reschedule, "start": block_start}, actor=kwargs["actor"],
        )


@pytest.mark.django_db(transaction=True)
def test_identity_accepted_while_booking_resolves_identity(guest_booking, monkeypatch):
    """Force the previously unsafe interleaving, not just a probabilistic race."""
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    specialist, guest, _, kwargs = guest_booking
    link = invite(specialist, guest)
    resolved = Event()
    accepted = Event()
    real_resolver = scheduling.specialist_user_id

    def resolve(staff):
        value = real_resolver(staff)
        if staff.pk == kwargs["staff"].pk and not resolved.is_set():
            assert value is None
            resolved.set()
            assert accepted.wait(timeout=15), "Acceptance did not finish"
        return value

    monkeypatch.setattr(scheduling, "specialist_user_id", resolve)

    def book():
        connections.close_all()
        try:
            with pytest.raises(scheduling.SchedulingError, match="تغییر کرده"):
                scheduling.create_appointment(**kwargs)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(book)
        try:
            assert resolved.wait(timeout=15), "Booking did not resolve identity"
            accept_guest_identity(actor=specialist, link_id=link.pk)
        finally:
            accepted.set()
        future.result(timeout=20)
    assert not Appointment.objects.filter(staff=kwargs["staff"]).exists()
    # An explicit retry after acceptance acquires the correct identity lock.
    assert scheduling.create_appointment(**kwargs).pk


@pytest.mark.django_db(transaction=True)
def test_booking_and_termination_cannot_both_succeed(guest_booking):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    specialist, guest, _, kwargs = guest_booking
    link = invite(specialist, guest)
    accept_guest_identity(actor=specialist, link_id=link.pk)
    barrier = Barrier(2)

    def perform(action):
        connections.close_all()
        try:
            barrier.wait(timeout=15)
            try:
                if action == "booking":
                    scheduling.create_appointment(**kwargs)
                else:
                    end_guest_identity(actor=specialist, link_id=link.pk)
                return action
            except ValidationError:
                return "blocked"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(perform, ("booking", "termination")))
    assert result.count("blocked") == 1, result
    link.refresh_from_db()
    booked = Appointment.objects.filter(
        staff=kwargs["staff"], status=Appointment.Status.CONFIRMED,
    ).exists()
    assert booked == link.is_confirmed
    assert booked if "booking" in result else not booked


@pytest.mark.django_db
def test_guest_calendar_excludes_cross_salon_and_personal_busy_intervals(
    guest_booking, owner_membership, salon_b,
):
    from datetime import time
    from types import SimpleNamespace
    from apps.salons.models import SalonMembership
    from apps.staff.guest_calendar import guest_calendar_context
    from apps.staff.models import StaffProfile, StaffWorkHours

    specialist, guest, _, kwargs = guest_booking
    start = kwargs["start"]
    day = start.date()
    request = SimpleNamespace(salon=kwargs["salon"], membership=owner_membership)
    link = invite(specialist, guest)
    pending = guest_calendar_context(request, day, day, day)["guest_day_presence"][0]
    assert pending["free_minutes"] == 0 and not pending["can_book"]
    accept_guest_identity(actor=specialist, link_id=link.pk)

    membership = SalonMembership.objects.create(
        salon=salon_b, user=specialist, role=SalonMembership.Role.SPECIALIST,
    )
    staff = StaffProfile.objects.create(salon=salon_b, membership=membership)
    service = Service.objects.create(
        salon=salon_b, name="خدمت محرمانه", duration_minutes=60, price_toman=1000,
    )
    staff.services.add(service)
    StaffWorkHours.objects.create(
        salon=salon_b, staff=staff, weekday=(day.weekday() + 2) % 7,
        start_time=time(8), end_time=time(20),
    )
    customer = Customer.objects.create(
        salon=salon_b, full_name="مشتری محرمانه", phone="+989121115521",
    )
    scheduling.create_appointment(
        salon=salon_b, customer=customer, staff=staff, service=service, start=start,
    )
    create_busy_time(
        actor=specialist, start=start + timedelta(hours=1, minutes=30),
        end=start + timedelta(hours=2), note="برنامه خصوصی",
    )
    row = guest_calendar_context(request, day, day, day)["guest_day_presence"][0]
    assert row["gaps"] == [
        (start + timedelta(hours=1), start + timedelta(hours=1, minutes=30)),
        (start + timedelta(hours=2), start + timedelta(hours=3)),
    ]
    assert row["free_minutes"] == 90 and row["can_book"]
    assert "مشتری محرمانه" not in str(row) and "برنامه خصوصی" not in str(row)
    end_guest_identity(actor=specialist, link_id=link.pk)
    ended = guest_calendar_context(request, day, day, day)["guest_day_presence"][0]
    assert ended["free_minutes"] == 0 and not ended["can_book"]
