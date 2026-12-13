from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.models import GuestProvider, GuestVisit


@pytest.mark.django_db
def test_guest_registration_does_not_create_membership(client, salon, owner_membership):
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="solo-guest-test", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    service=Service.objects.create(salon=salon, name="میکاپ", duration_minutes=60, price_toman=1000000)
    client.force_login(owner_membership.user)
    session=client.session
    session["active_salon_id"]=str(salon.pk)
    session.save()
    url=reverse("staff:guests")
    count=SalonMembership.objects.filter(salon=salon).count()
    response=client.post(url, {"action":"guest","name":"همکار مهمان","services":[service.pk]})
    assert response.status_code == 302
    assert SalonMembership.objects.filter(salon=salon).count() == count
    guest=GuestProvider.scoped(salon).get()
    payload={"action":"visit","guest":guest.pk,"day":(timezone.localdate()+timedelta(days=1)).isoformat(),"start_time":"10:00","end_time":"12:00","mode":"percent","amount":30}
    assert client.post(url,payload).status_code == 302
    assert client.post(url,payload).status_code == 200
    assert GuestVisit.scoped(salon).count()==1
    assert client.get(url).status_code == 200
