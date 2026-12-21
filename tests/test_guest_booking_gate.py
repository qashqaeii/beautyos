from datetime import timedelta
import pytest
from django.test import override_settings
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import create_appointment
from apps.customers.models import Customer
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.services.models import Service
from apps.staff.models import GuestProvider, GuestVisit
from apps.staff.guest_booking import prepare_guest_profile, solo_booking_profiles


@pytest.mark.django_db
@override_settings(BEAUTYOS_GUEST_BOOKING_ENABLED=False)
def test_guest_booking_is_gated_and_links_exact_presence(salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-guest-book-gate", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    service = Service.objects.create(salon=salon, name="میکاپ", duration_minutes=30, price_toman=1000000)
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115507")
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    guest.services.add(service)
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    start = (timezone.localtime()+timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    visit = GuestVisit.objects.create(salon=salon, guest=guest, day=start.date(), start_time=start.time(),
        end_time=(start+timedelta(hours=1)).time(), mode="percent", amount=30)
    kwargs = dict(salon=salon, customer=customer, staff=profile, service=service, start=start, actor=owner_membership.user)
    assert not solo_booking_profiles(salon, owner_membership).filter(pk=profile.pk).exists()
    with pytest.raises(ValidationError):
        create_appointment(**kwargs)
    with override_settings(BEAUTYOS_GUEST_BOOKING_ENABLED=True):
        assert solo_booking_profiles(salon, owner_membership).filter(pk=profile.pk).exists()
        with pytest.raises(ValidationError):
            create_appointment(**{**kwargs, "source": Appointment.Source.PUBLIC})
        with pytest.raises(ValidationError):
            create_appointment(**{**kwargs, "start": start+timedelta(minutes=45)})
        appt = create_appointment(**kwargs)
        assert appt.guest_visit_id == visit.pk
        assert appt.staff_id == profile.pk
        with pytest.raises(ValidationError):
            create_appointment(**kwargs)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("mode,amount,expected", [
    ("percent", 30, 300000), ("fixed", 100000, 0), ("rent", 100000, 0),
])
def test_concurrent_guest_booking_and_commission_lifecycle(salon, owner_membership, mode, amount, expected):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections, connection, connections
    from apps.appointments.services.lifecycle import complete_appointment, cancel_appointment, AppointmentLifecycleError
    from apps.commissions.models import CommissionEntry
    from apps.commissions.services import (
        recognize_commission_for_appointment, staff_outstanding_commission,
        audit_appointment_commission_consistency,
    )

    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-guest-race", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    service = Service.objects.create(salon=salon, name="میکاپ", duration_minutes=30, price_toman=1000000)
    customers = [
        Customer.objects.create(salon=salon, full_name="مشتری", phone=phone)
        for phone in ("+989121115510", "+989121115511")
    ]
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    guest.services.add(service)
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    start = (timezone.localtime()+timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    visit = GuestVisit.objects.create(salon=salon, guest=guest, day=start.date(),
        start_time=start.time(), end_time=(start+timedelta(hours=1)).time(), mode=mode, amount=amount)
    actor = owner_membership.user
    barrier = Barrier(2)

    def book(customer):
        return create_appointment(salon=salon, customer=customer, staff=profile,
            service=service, start=start, actor=actor)

    def worker(customer):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return book(customer).pk
        except ValidationError as exc:
            assert "تداخل" in str(exc)
            return None
        finally:
            connections.close_all()

    with override_settings(BEAUTYOS_GUEST_BOOKING_ENABLED=True):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(worker, customers))
        assert sum(pk is not None for pk in results) == 1
        winner = next(pk for pk in results if pk is not None)
        assert Appointment.scoped(salon).filter(guest_visit=visit).count() == 1
        appt = Appointment.scoped(salon).get(pk=winner)
        assert appt.guest_visit_id == visit.pk
        appt = complete_appointment(salon=salon, appointment_id=winner)
        entry = CommissionEntry.objects.get(appointment=appt)
        assert entry.commission_amount_toman == expected
        assert entry.rule_snapshot["guest_visit_id"] == visit.pk
        assert entry.rule_snapshot["mode"] == "guest_" + mode
        assert recognize_commission_for_appointment(appt).pk == entry.pk
        complete_appointment(salon=salon, appointment_id=winner)
        assert CommissionEntry.objects.filter(appointment=appt).count() == 1
        assert staff_outstanding_commission(salon=salon, staff=profile) == expected
        cancel_appointment(salon=salon, appointment_id=winner)
        cancel_appointment(salon=salon, appointment_id=winner)
        entry.refresh_from_db()
        assert entry.status == CommissionEntry.Status.VOID
        assert staff_outstanding_commission(salon=salon, staff=profile) == 0
        assert not audit_appointment_commission_consistency(salon=salon)
        with pytest.raises(AppointmentLifecycleError):
            complete_appointment(salon=salon, appointment_id=winner)
        replacement = book(customers[0])
        assert replacement.pk != winner
        assert replacement.guest_visit_id == visit.pk
