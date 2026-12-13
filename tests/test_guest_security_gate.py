from datetime import timedelta, time
from uuid import uuid4
import pytest
from django.core.exceptions import ValidationError, PermissionDenied
from django.utils import timezone
from apps.staff.models import GuestProvider, GuestVisit, GuestVisitPayment
from apps.staff.guest_forms import GuestVisitForm
from apps.staff.guest_booking import prepare_guest_profile, guest_booking_enabled
from apps.staff.guest_finance import recognize_visit, pay_visit
from apps.finance.periods import create_agreement


@pytest.mark.django_db
def test_guest_gate_defaults_off_and_no_monthly_agreement(salon, owner_membership):
    assert not guest_booking_enabled()
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    with pytest.raises(ValidationError):
        create_agreement(salon=salon, staff_id=profile.pk, month=timezone.localdate(),
            mode="salary", amount=100000, actor=owner_membership.user)


@pytest.mark.django_db
def test_guest_form_rejects_zero_fixed_and_invalid_percent(salon):
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    data={"guest":guest.pk,"day":(timezone.localdate()+timedelta(days=1)).isoformat(),
          "start_time":"10:00","end_time":"12:00","mode":"fixed","amount":0}
    assert not GuestVisitForm(data,salon=salon).is_valid()
    assert not GuestVisitForm({**data,"mode":"percent","amount":101},salon=salon).is_valid()
    assert GuestVisitForm({**data,"mode":"percent","amount":30},salon=salon).is_valid()


@pytest.mark.django_db
def test_guest_finance_rejects_future_and_unauthorized_actor(salon, owner_membership):
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    visit = GuestVisit.objects.create(salon=salon,guest=guest,day=timezone.localdate()+timedelta(days=1),
        start_time=time(10),end_time=time(12),mode="rent",amount=100000)
    with pytest.raises(PermissionDenied):
        recognize_visit(salon=salon,visit_id=visit.pk,actor=None)
    with pytest.raises(ValidationError):
        recognize_visit(salon=salon,visit_id=visit.pk,actor=owner_membership.user)
    assert not GuestVisitPayment.scoped(salon).exists()
