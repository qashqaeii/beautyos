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
