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
    assert client.post(url,{"phone":"09121234563","role":"manager","first_name":"مریم","last_name":"رضایی","job_title":"نظافت","employment_type":"part_time","agreed_salary_toman":"۵٬۰۰۰٬۰۰۰"}).status_code==302
    invitation=SalonInvitation.objects.get(salon=salon)
    assert invitation.role==SalonMembership.Role.SUPPORT
    assert invitation.support_employment.agreed_salary_toman==5000000
    from apps.salons.invitations import accept_invitation
    invitee=User.objects.create_user(phone=invitation.phone,full_name="مریم رضایی")
    joined=accept_invitation(invitation.token,invitee)
    assert joined.support_employment.job_title=="نظافت"
    assert not SupportSalary.objects.filter(member=joined).exists()
    client.force_login(worker)
    assert client.get(url).status_code==403
