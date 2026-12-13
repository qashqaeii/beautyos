from datetime import timedelta,time
from uuid import uuid4
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.staff.models import GuestProvider,GuestVisit,GuestVisitObligation,GuestVisitPayment
from apps.platform_admin.models import SubscriptionPlan,SalonSubscription


@pytest.mark.django_db
def test_owner_financial_workspace_records_partial_payment(client,salon,owner_membership):
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="solo-guest-ui",name="Solo",product_tier="solo")
    SalonSubscription.objects.create(salon=salon,plan=plan,status="active",starts_at=now,ends_at=now+timedelta(days=30))
    guest=GuestProvider.objects.create(salon=salon,name="مهمان")
    visit=GuestVisit.objects.create(salon=salon,guest=guest,day=timezone.localdate()-timedelta(days=1),
        start_time=time(10),end_time=time(12),mode="fixed",amount=1000000)
    client.force_login(owner_membership.user)
    session=client.session
    session["active_salon_id"]=str(salon.pk)
    session.save()
    url=reverse("staff:guest_finances")
    assert client.get(url).status_code==200
    assert client.post(url,{"action":"recognize","target":visit.pk}).status_code==302
    row=GuestVisitObligation.scoped(salon).get(visit=visit)
    payload={"action":"payment","target":row.pk,"amount":"400000","request_key":str(uuid4())}
    assert client.post(url,payload).status_code==302
    assert client.post(url,payload).status_code==302
    assert GuestVisitPayment.scoped(salon).count()==1
    response=client.get(url)
    assert response.context["totals"]["fixed_due"]==600000
    assert response.context["totals"]["fixed_paid"]==400000
