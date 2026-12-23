"""A release diagnostic must be aggregate-only and must not change bookings."""
from datetime import timedelta
from io import StringIO
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.models import GuestProvider, SpecialistBusyTime, SpecialistGuestLink, StaffProfile


@pytest.mark.django_db
def test_specialist_preflight_counts_cross_salon_and_personal_overlap(salon, salon_b):
    specialist = User.objects.create_user(phone="+989121177701")
    other = User.objects.create_user(phone="+989121177702")
    formal = StaffProfile.objects.create(salon=salon, membership=SalonMembership.objects.create(
        salon=salon, user=specialist, role=SalonMembership.Role.SPECIALIST))
    unrelated = StaffProfile.objects.create(salon=salon_b, membership=SalonMembership.objects.create(
        salon=salon_b, user=other, role=SalonMembership.Role.SPECIALIST))
    provider = GuestProvider.objects.create(salon=salon_b, name="همکار محرمانه")
    link = SpecialistGuestLink.objects.create(
        guest=provider, user=specialist, salon_accepted_at=timezone.now(),
        specialist_accepted_at=timezone.now(),
    )
    guest = StaffProfile.objects.create(salon=salon_b, guest=provider)
    day = timezone.now() + timedelta(days=1)
    def book(staff, venue, start, status=Appointment.Status.CONFIRMED):
        customer, _ = Customer.objects.get_or_create(salon=venue, phone="+989121177703", defaults={"full_name": "نام محرمانه"})
        service, _ = Service.objects.get_or_create(salon=venue, name="خدمت محرمانه", defaults={"duration_minutes": 30, "price_toman": 1000})
        return Appointment.objects.create(salon=venue, staff=staff, customer=customer, service=service,
            start_at=start, end_at=start+timedelta(minutes=30), status=status)
    book(formal, salon, day)
    book(guest, salon_b, day+timedelta(minutes=15))
    book(unrelated, salon_b, day)
    book(formal, salon, day, Appointment.Status.CANCELLED)
    SpecialistBusyTime.objects.create(user=specialist, start_at=day+timedelta(minutes=20),
        end_at=day+timedelta(minutes=40), note="یادداشت محرمانه")
    SpecialistBusyTime.objects.create(user=specialist, start_at=day+timedelta(minutes=40),
        end_at=day+timedelta(minutes=55))
    before = Appointment.objects.count(), SpecialistBusyTime.objects.count()
    output = StringIO()
    call_command("audit_specialist_calendar", days=3, stdout=output)
    report = json.loads(output.getvalue())
    assert report == {
        "days": 3, "accounts_examined": 2, "salon_appointments": 3, "personal_blocks": 2,
        "accounts_with_conflicts": 1, "salon_overlap_accounts": 1,
        "cross_salon_overlap_accounts": 1, "salon_personal_overlap_accounts": 1,
        "personal_overlap_accounts": 0,
    }
    assert not any(value in output.getvalue() for value in ("محرمانه", specialist.phone, other.phone))
    with pytest.raises(CommandError):
        call_command("audit_specialist_calendar", days=3, strict=True, stdout=StringIO())
    assert (Appointment.objects.count(), SpecialistBusyTime.objects.count()) == before
    # A revoked guest affiliation must not be included in the account audit.
    link.revoked_at = timezone.now()
    link.save(update_fields=["revoked_at", "updated_at"])
    output = StringIO()
    call_command("audit_specialist_calendar", days=3, stdout=output)
    report = json.loads(output.getvalue())
    assert report["cross_salon_overlap_accounts"] == 0
    assert report["salon_appointments"] == 2
    assert report["salon_personal_overlap_accounts"] == 1


@pytest.mark.django_db
def test_specialist_preflight_empty_window_and_invalid_horizon():
    output = StringIO()
    call_command("audit_specialist_calendar", days=1, strict=True, stdout=output)
    assert json.loads(output.getvalue())["accounts_with_conflicts"] == 0
    with pytest.raises(CommandError):
        call_command("audit_specialist_calendar", days=366, stdout=StringIO())
