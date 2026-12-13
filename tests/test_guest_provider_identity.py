from datetime import timedelta
import pytest
from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.staff.models import StaffProfile, GuestProvider, GuestVisit
from apps.staff.guest_booking import prepare_guest_profile, confirmed_guest_visit
from apps.salons.models import SalonMembership
from apps.appointments.services.scheduling import staff_is_available, SchedulingError


@pytest.mark.django_db
def test_guest_profile_has_no_login_and_is_not_publicly_bookable(salon, owner_membership):
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    count = SalonMembership.objects.filter(salon=salon).count()
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    assert prepare_guest_profile(salon=salon, guest_id=guest.pk).pk == profile.pk
    assert profile.membership_id is None and profile.user is None
    assert not profile.is_bookable
    assert SalonMembership.objects.filter(salon=salon).count() == count
    with pytest.raises(IntegrityError), transaction.atomic():
        StaffProfile.objects.create(salon=salon)
    with pytest.raises(IntegrityError), transaction.atomic():
        StaffProfile.objects.create(salon=salon, guest=guest, membership=owner_membership)


@pytest.mark.django_db
def test_guest_presence_requires_exact_date_and_full_service(salon):
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    start = timezone.localtime() + timedelta(days=2)
    start = start.replace(hour=10, minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=1)
    visit = GuestVisit.objects.create(salon=salon, guest=guest, day=start.date(),
        start_time=start.time(), end_time=end.time(), mode="percent", amount=30)
    assert confirmed_guest_visit(salon=salon, profile=profile, start=start, end=end) == visit
    with pytest.raises(ValidationError):
        confirmed_guest_visit(salon=salon, profile=profile, start=start, end=end+timedelta(minutes=1))
    with pytest.raises(SchedulingError):
        staff_is_available(profile, start, end)
    visit.cancelled = True
    visit.save()
    with pytest.raises(ValidationError):
        confirmed_guest_visit(salon=salon, profile=profile, start=start, end=end)
