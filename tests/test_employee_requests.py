import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership, SupportLeave

@pytest.mark.django_db
def test_support_leave_review_queue(client,salon,salon_b,owner_membership):
    user=User.objects.create_user(phone="+989121234561",full_name="ریحانه خدمات")
    member=SalonMembership.objects.create(salon=salon,user=user,role=SalonMembership.Role.SUPPORT)
    other=SalonMembership.objects.create(salon=salon_b,user=user,role=SalonMembership.Role.SUPPORT)
    today=timezone.localdate()
    mine=SupportLeave.objects.create(member=member,start_date=today,end_date=today,reason="درخواست خودی")
    foreign=SupportLeave.objects.create(member=other,start_date=today,end_date=today,reason="درخواست خارجی")
    url=reverse("dashboard:specialist_requests_review")
    client.force_login(owner_membership.user)
    response=client.get(url,{"q":"خدمات ريحانه","role":"support"})
    assert response.status_code==200
    assert response.context["page"].paginator.count==1
    assert client.post(url,{"source":"support","request_id":foreign.pk,"decision":"approved"}).status_code==404
    assert client.post(url,{"source":"support","request_id":mine.pk,"decision":"approved"}).status_code==302
    mine.refresh_from_db()
    foreign.refresh_from_db()
    assert mine.status=="approved" and foreign.status=="pending"
    assert client.get(url,{"tab":"history"}).context["page"].paginator.count==1
    client.force_login(user)
    assert client.get(url).status_code==403
