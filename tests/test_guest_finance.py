from datetime import timedelta, time
from uuid import uuid4
import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.staff.models import GuestProvider, GuestVisit
from apps.staff.guest_finance import recognize_visit, pay_visit
from apps.finance.ledger import source_event


@pytest.mark.django_db
@pytest.mark.parametrize("mode,inbound",[("fixed",False),("rent",True)])
def test_visit_obligation_and_idempotent_partial_payment(salon, owner_membership, mode, inbound):
    guest=GuestProvider.objects.create(salon=salon,name="مهمان")
    visit=GuestVisit.objects.create(salon=salon,guest=guest,day=timezone.localdate()-timedelta(days=1),
        start_time=time(10),end_time=time(12),mode=mode,amount=1000000)
    actor=owner_membership.user
    row=recognize_visit(salon=salon,visit_id=visit.pk,actor=actor)
    assert recognize_visit(salon=salon,visit_id=visit.pk,actor=actor).pk==row.pk
    key=uuid4()
    args=dict(salon=salon,obligation_id=row.pk,amount=400000,request_key=key,note="",actor=actor)
    payment=pay_visit(**args)
    assert pay_visit(**args).pk==payment.pk
    assert source_event(salon,"guest_visit",payment.pk)[2]==inbound
    with pytest.raises(ValidationError):
        pay_visit(**{**args,"request_key":uuid4(),"amount":600001})
