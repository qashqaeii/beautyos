"""Owner-side consent lifecycle and reception privacy regressions."""
from datetime import timedelta, time

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import create_appointment
from apps.customers.models import Customer
from apps.dashboard.receptionist_workspace import specialist_status_rows
from apps.dashboard.role_services import staff_capacity_for_day
from apps.platform_admin.models import SalonSubscription, SubscriptionPlan
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.collaboration import (
    accept_guest_identity, invite_registered_guest, revoke_guest_identity_by_salon,
)
from apps.staff.guest_forms import GuestVisitForm
from apps.staff.models import GuestProvider, SpecialistGuestLink, StaffProfile, StaffWorkHours
from apps.staff.travel import save_travel_policy


@pytest.fixture
def registry(client, salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-identity-registry", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active",
        starts_at=now, ends_at=now+timedelta(days=30))
    specialist = User.objects.create_user(phone="+989121115580")
    guest = GuestProvider.objects.create(salon=salon, name="همکار مهمان", phone=specialist.phone)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    return specialist, guest, owner_membership.user


@pytest.mark.django_db
def test_owner_invites_explicitly_and_specialist_must_accept(client, registry, salon):
    specialist, guest, owner = registry
    url = reverse("staff:guests")
    assert not SpecialistGuestLink.objects.filter(guest=guest).exists()
    assert client.post(url, {"action": "invite_identity", "guest": guest.pk}).status_code == 302
    link = SpecialistGuestLink.objects.get(guest=guest)
    assert link.user == specialist and not link.is_confirmed
    assert not SalonMembership.objects.filter(salon=salon, user=specialist).exists()
    assert client.post(url, {"action": "invite_identity", "guest": guest.pk}).status_code == 302
    assert SpecialistGuestLink.objects.filter(guest=guest).count() == 1
    assert not GuestVisitForm(salon=salon).fields["guest"].queryset.filter(pk=guest.pk).exists()
    accept_guest_identity(actor=specialist, link_id=link.pk)
    link.refresh_from_db()
    assert link.is_confirmed
    assert GuestVisitForm(salon=salon).fields["guest"].queryset.filter(pk=guest.pk).exists()
    assert client.post(url, {"action": "end_identity", "guest": guest.pk}).status_code == 302
    link.refresh_from_db()
    assert link.revoked_at and not link.is_confirmed
    assert not GuestVisitForm(salon=salon).fields["guest"].queryset.filter(pk=guest.pk).exists()


@pytest.mark.django_db
def test_invitation_withdrawal_and_foreign_guest_are_guarded(client, registry, salon, salon_b):
    specialist, guest, owner = registry
    link = invite_registered_guest(actor=owner, salon=salon, guest_id=guest.pk)
    other = GuestProvider.objects.create(salon=salon_b, name="همکار خارجی", phone=specialist.phone)
    url = reverse("staff:guests")
    assert client.post(url, {"action": "invite_identity", "guest": other.pk}).status_code == 403
    assert not SpecialistGuestLink.objects.filter(guest=other).exists()
    assert client.post(url, {"action": "withdraw_identity", "guest": guest.pk}).status_code == 302
    link.refresh_from_db()
    assert link.revoked_at and link.specialist_accepted_at is None
    with pytest.raises(PermissionDenied):
        accept_guest_identity(actor=specialist, link_id=link.pk)


@pytest.mark.django_db
def test_salon_cannot_end_or_archive_guest_with_future_booking(client, registry, salon):
    specialist, guest, owner = registry
    link = invite_registered_guest(actor=owner, salon=salon, guest_id=guest.pk)
    accept_guest_identity(actor=specialist, link_id=link.pk)
    staff = StaffProfile.objects.create(salon=salon, guest=guest)
    service = Service.objects.create(salon=salon, name="خدمت", duration_minutes=30, price_toman=1000)
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115581")
    start = timezone.now()+timedelta(days=2)
    booking = Appointment.objects.create(salon=salon, staff=staff, customer=customer, service=service,
        start_at=start, end_at=start+timedelta(minutes=30), status=Appointment.Status.CONFIRMED)
    with pytest.raises(ValidationError, match="نوبت فعال"):
        revoke_guest_identity_by_salon(actor=owner, salon=salon, guest_id=guest.pk)
    assert client.post(reverse("staff:guests"), {"action": "archive", "guest": guest.pk}).status_code == 302
    guest.refresh_from_db()
    link.refresh_from_db()
    assert guest.is_active and link.is_confirmed
    booking.cancel()
    revoke_guest_identity_by_salon(actor=owner, salon=salon, guest_id=guest.pk)
    assert Appointment.objects.filter(pk=booking.pk).exists()


@pytest.mark.django_db
def test_reception_observes_global_busy_and_travel_without_foreign_details(salon, salon_b):
    specialist = User.objects.create_user(phone="+989121115582")
    start = (timezone.localtime()+timedelta(days=4)).replace(hour=10, minute=0, second=0, microsecond=0)
    profiles = []
    for venue in (salon, salon_b):
        membership = SalonMembership.objects.create(salon=venue, user=specialist, role=SalonMembership.Role.SPECIALIST)
        profile = StaffProfile.objects.create(salon=venue, membership=membership)
        StaffWorkHours.objects.create(salon=venue, staff=profile, weekday=(start.date().weekday()+2)%7,
            start_time=time(8), end_time=time(14))
        profiles.append(profile)
    service = Service.objects.create(salon=salon_b, name="خدمت محرمانه", duration_minutes=60, price_toman=1000)
    profiles[1].services.add(service)
    customer = Customer.objects.create(salon=salon_b, full_name="مشتری محرمانه", phone="+989121115583")
    save_travel_policy(actor=specialist, minutes=30)
    create_appointment(salon=salon_b, staff=profiles[1], service=service, customer=customer, start=start)
    for offset in (-15, 15, 75):
        row = specialist_status_rows(salon, start.date(), start+timedelta(minutes=offset))[0]
        assert row["key"] == "busy" and row["current"] is None and row["next"] is None
        assert "خدمت محرمانه" not in str(row) and "مشتری محرمانه" not in str(row)
    row = specialist_status_rows(salon, start.date(), start+timedelta(minutes=90))[0]
    assert row["key"] == "free"
    capacity = staff_capacity_for_day(profiles[0], start.date())
    assert capacity["booked_minutes"] == 0
    assert capacity["unavailable_minutes"] == 120
    assert capacity["free_minutes"] == 240
