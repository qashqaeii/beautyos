from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.retention.models import FollowUp, AutomationMessage
from apps.retention.solo_growth import daily_growth_review
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.fixture
def solo_owner(salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-growth-test", name="Solo", product_tier="solo")
    SalonSubscription.objects.update_or_create(salon=salon, defaults={
        "plan": plan, "status": "active", "starts_at": now,
        "ends_at": now + timedelta(days=30),
    })
    return owner_membership


@pytest.mark.django_db
def test_daily_review_permission(salon, salon_b, owner_membership, solo_owner):
    with pytest.raises(PermissionDenied):
        daily_growth_review(salon=salon_b, membership=solo_owner)
    with pytest.raises(PermissionDenied):
        daily_growth_review(salon=salon, membership=None)
    with pytest.raises(ValueError):
        daily_growth_review(salon=salon, membership=solo_owner, limit=0)


@pytest.mark.django_db
def test_daily_review_deduplicates_and_has_no_side_effects(salon, salon_b, solo_owner):
    now = timezone.now()
    profile, _ = StaffProfile.objects.get_or_create(salon=salon, membership=solo_owner)
    profile.is_active = True
    profile.is_bookable = True
    profile.save(update_fields=["is_active", "is_bookable"])
    service = Service.objects.create(salon=salon, name="ترمیم ناخن", duration_minutes=30,
                                     price_toman=500000, revisit_days=21)
    profile.services.add(service)

    def customer(index, consent=True, tenant=salon):
        return Customer.objects.create(salon=tenant, full_name=f"مشتری {index}",
            phone=f"+98912123{index:04d}", marketing_consent=consent)

    def followup(c, key="cycle"):
        return FollowUp.objects.create(salon=c.salon, customer=c, cycle_key=key,
                                      reason="نیازمند پیگیری", days_since_visit=40)

    def appointment(c, start, status):
        return Appointment.objects.create(salon=salon, customer=c, staff=profile,
            service=service, start_at=start, end_at=start+timedelta(minutes=30),
            status=status, price_toman=500000)

    returning = customer(1)
    followup(returning)
    appointment(returning, now-timedelta(days=28), Appointment.Status.COMPLETED)
    generic = customer(2)
    followup(generic)
    no_consent = customer(3, False)
    followup(no_consent)
    appointment(no_consent, now-timedelta(days=35), Appointment.Status.COMPLETED)
    booked = customer(4)
    followup(booked)
    appointment(booked, now+timedelta(days=1), Appointment.Status.CONFIRMED)
    other = customer(5, tenant=salon_b)
    followup(other)
    contacted = customer(6)
    contact_followup = followup(contacted)
    AutomationMessage.objects.create(salon=salon, customer=contacted,
        followup=contact_followup, kind="winback", source_key="test-contact",
        text="پیگیری", due_at=now, expires_at=now+timedelta(days=1), status="pending")

    before = (Appointment.objects.count(), FollowUp.objects.count(), AutomationMessage.objects.count())
    review = daily_growth_review(salon=salon, membership=solo_owner)
    assert review["preview_only"] is True
    assert [(r["customer_id"], r["kind"]) for r in review["actions"]] == [
        (returning.pk, "rebooking"), (generic.pk, "followup"),
    ]
    assert daily_growth_review(salon=salon, membership=solo_owner, limit=1)["actions"] == review["actions"][:1]
    assert (Appointment.objects.count(), FollowUp.objects.count(), AutomationMessage.objects.count()) == before
