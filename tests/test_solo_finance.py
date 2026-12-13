from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.appointments.services.lifecycle import complete_appointment, cancel_appointment
from apps.commissions.models import CommissionEntry, CommissionRule
from apps.commissions.services import recognize_commission_for_appointment, staff_outstanding_commission, audit_appointment_commission_consistency
from apps.customers.models import Customer
from apps.finance.periods import create_agreement
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_solo_owner_completion_has_no_commission_liability(salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-finance-test", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    service = Service.objects.create(salon=salon, name="مانیکور", duration_minutes=30, price_toman=1000000)
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115509")
    CommissionRule.objects.create(salon=salon, percent=50, is_active=True)
    appt = Appointment.objects.create(salon=salon, staff=staff, customer=customer, service=service,
        start_at=now, end_at=now+timedelta(minutes=30), price_toman=1000000, status=Appointment.Status.CONFIRMED)
    appt = complete_appointment(salon=salon, appointment_id=appt.pk)
    entry = CommissionEntry.objects.get(appointment=appt)
    assert entry.commission_amount_toman == 0
    assert entry.rule_snapshot["mode"] == "solo_owner"
    assert recognize_commission_for_appointment(appt).pk == entry.pk
    assert staff_outstanding_commission(salon=salon, staff=staff) == 0
    assert not audit_appointment_commission_consistency(salon=salon)
    cancel_appointment(salon=salon, appointment_id=appt.pk)
    entry.refresh_from_db()
    assert entry.status == CommissionEntry.Status.VOID
    with pytest.raises(ValidationError, match="پلن متخصص مستقل"):
        create_agreement(salon=salon, staff_id=staff.pk, month=timezone.localdate(), mode="salary", amount=1000000, actor=owner_membership.user)


@pytest.mark.django_db
def test_existing_recognition_is_not_rewritten_on_solo_transition(salon, owner_membership):
    now = timezone.now()
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    service = Service.objects.create(salon=salon, name="خدمت", duration_minutes=30, price_toman=1000000)
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115508")
    appt = Appointment.objects.create(salon=salon, staff=staff, customer=customer, service=service,
        start_at=now, end_at=now+timedelta(minutes=30), price_toman=1000000, status=Appointment.Status.COMPLETED)
    entry = CommissionEntry.objects.get(appointment=appt)
    original = entry.commission_amount_toman
    assert original > 0
    plan = SubscriptionPlan.objects.create(code="solo-finance-history", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    assert recognize_commission_for_appointment(appt).commission_amount_toman == original
