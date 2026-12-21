from datetime import timedelta, time
from types import SimpleNamespace
import pytest
from django.utils import timezone
from django.test import override_settings
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.staff.models import GuestProvider, GuestVisit
from apps.staff.guest_booking import prepare_guest_profile
from apps.staff.guest_calendar import guest_calendar_context


@pytest.mark.django_db
@override_settings(BEAUTYOS_GUEST_BOOKING_ENABLED=False)
def test_guest_calendar_distinguishes_presence_from_booking(salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-calendar-guest", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    day = timezone.localdate()+timedelta(days=2)
    visit = GuestVisit.objects.create(salon=salon, guest=guest, day=day, start_time=time(10), end_time=time(12), mode="percent", amount=30)
    request = SimpleNamespace(salon=salon, membership=owner_membership)
    ctx = guest_calendar_context(request, day, day, day)
    assert ctx["guest_presence_counts"] == {day: 1}
    assert ctx["guest_day_presence"][0]["visit"] == visit
    assert ctx["guest_day_presence"][0]["profile_id"] == profile.pk
    assert not ctx["guest_day_presence"][0]["can_book"]
    assert not guest_calendar_context(request, day, day, day, staff_id=profile.pk+10000)["guest_day_presence"]
    visit.cancelled = True
    visit.save()
    assert not guest_calendar_context(request, day, day, day)["guest_day_presence"]
