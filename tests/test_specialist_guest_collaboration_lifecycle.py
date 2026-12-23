"""Regression tests for consent and safe guest-collaboration termination."""
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.services.models import Service
from apps.staff.collaboration import (
    accept_guest_identity, decline_guest_identity, end_guest_identity,
)
from apps.staff.models import GuestProvider, SpecialistGuestLink, StaffProfile


@pytest.fixture
def guest_link(db, salon):
    specialist = User.objects.create_user(phone="+989121239931")
    guest = GuestProvider.objects.create(salon=salon, name="متخصص مهمان")
    link = SpecialistGuestLink.objects.create(
        guest=guest, user=specialist, salon_accepted_at=timezone.now(),
    )
    return specialist, guest, link


@pytest.mark.django_db
def test_declining_pending_invitation_does_not_accept_it(guest_link):
    specialist, _, link = guest_link
    decline_guest_identity(actor=specialist, link_id=link.pk)
    link.refresh_from_db()
    assert link.revoked_at is not None
    assert link.specialist_accepted_at is None
    with pytest.raises(PermissionDenied):
        accept_guest_identity(actor=specialist, link_id=link.pk)


@pytest.mark.django_db
def test_guest_invitation_and_termination_are_owner_scoped(guest_link):
    specialist, _, link = guest_link
    stranger = User.objects.create_user(phone="+989121239932")
    with pytest.raises(PermissionDenied):
        accept_guest_identity(actor=stranger, link_id=link.pk)
    accept_guest_identity(actor=specialist, link_id=link.pk)
    with pytest.raises(PermissionDenied):
        decline_guest_identity(actor=specialist, link_id=link.pk)
    with pytest.raises(PermissionDenied):
        end_guest_identity(actor=stranger, link_id=link.pk)
    end_guest_identity(actor=specialist, link_id=link.pk)
    link.refresh_from_db()
    assert link.revoked_at is not None
    with pytest.raises(PermissionDenied):
        end_guest_identity(actor=specialist, link_id=link.pk)


@pytest.mark.django_db
def test_future_active_guest_booking_blocks_termination(guest_link, salon):
    specialist, guest, link = guest_link
    accept_guest_identity(actor=specialist, link_id=link.pk)
    staff = StaffProfile.objects.create(salon=salon, guest=guest)
    service = Service.objects.create(
        salon=salon, name="خدمت مهمان", duration_minutes=30, price_toman=1000,
    )
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری رزرو", phone="+989121239933",
    )
    start = timezone.now() + timedelta(days=3)
    booking = Appointment.objects.create(
        salon=salon, staff=staff, service=service, customer=customer,
        start_at=start, end_at=start + timedelta(minutes=30),
        status=Appointment.Status.CONFIRMED,
    )
    with pytest.raises(ValidationError):
        end_guest_identity(actor=specialist, link_id=link.pk)
    link.refresh_from_db()
    assert link.revoked_at is None
    booking.status = Appointment.Status.CANCELLED
    booking.save(update_fields=["status", "updated_at"])
    end_guest_identity(actor=specialist, link_id=link.pk)
    link.refresh_from_db()
    assert link.revoked_at is not None
    assert Appointment.objects.filter(pk=booking.pk).exists()
