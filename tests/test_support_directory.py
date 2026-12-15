import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership, SalonInvitation, SupportSalary

@pytest.mark.django_db
def test_support_directory_invitation_and_scope(client,salon,salon_b,owner_membership):
    worker=User.objects.create_user(phone="+989121234561",full_name="ریحانه خدمات")
    member=SalonMembership.objects.create(salon=salon,user=worker,role=SalonMembership.Role.SUPPORT)
    other=User.objects.create_user(phone="+989121234562",full_name="نیروی خارجی")
    SalonMembership.objects.create(salon=salon_b,user=other,role=SalonMembership.Role.SUPPORT)
    SupportSalary.objects.create(member=member,period=timezone.localdate(),amount_toman=1000)
    client.force_login(owner_membership.user)
    url=reverse("dashboard:support_directory")
    response=client.get(url,{"q":"خدمات ريحانه"})
    assert response.status_code==200
    assert response.context["counts"]["active"]==1
    assert response.context["counts"]["balance"]==1000
    assert response.context["page"].paginator.count==1
    assert client.post(url,{"phone":"09121234563","role":"manager"}).status_code==302
    assert SalonInvitation.objects.get(salon=salon).role==SalonMembership.Role.SUPPORT
    client.force_login(worker)
    assert client.get(url).status_code==403
