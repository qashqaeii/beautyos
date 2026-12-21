from datetime import timedelta
import pytest
from django.utils import timezone
from django.urls import reverse
from apps.accounts.models import User
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile
from apps.services.models import Service
from apps.appointments.forms import AppointmentForm


@pytest.mark.django_db
def test_solo_booking_locks_owner_on_server(salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-book-test", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    owner = StaffProfile.objects.create(salon=salon, membership=owner_membership)
    other_user = User.objects.create_user(phone="+989121239876")
    other = SalonMembership.objects.create(salon=salon, user=other_user, role="specialist", is_active=False)
    other_profile = StaffProfile.objects.create(salon=salon, membership=other)
    service = Service.objects.create(salon=salon, name="مانیکور", duration_minutes=30, price_toman=100000)
    owner.services.add(service)
    other_profile.services.add(service)
    form = AppointmentForm(salon=salon, membership=owner_membership, locked_staff=other_profile)
    assert form.locked_staff is None
    assert form.initial['staff'] == owner.pk
    locked = AppointmentForm(salon=salon, membership=owner_membership, locked_staff=owner)
    assert locked.locked_staff == owner
    assert list(locked.fields['staff'].queryset) == [owner]
    assert list(form.fields["staff"].queryset) == [owner]
    assert list(form.fields["service"].queryset) == [service]
    forged = AppointmentForm({"staff":other_profile.pk,"service":service.pk}, salon=salon, membership=owner_membership)
    assert not forged.is_valid()
    assert "staff" in forged.errors


@pytest.mark.django_db
def test_solo_without_provider_has_no_bookable_staff(salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-book-empty", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    form = AppointmentForm(salon=salon, membership=owner_membership)
    assert not form.fields["staff"].queryset.exists()
    assert not form.fields["service"].queryset.exists()
