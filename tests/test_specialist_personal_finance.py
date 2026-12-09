import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile
from apps.commissions.models import CommissionEntry, CommissionSettlement

@pytest.mark.django_db
def test_personal_finance_cash_partial_and_private_detail(client, salon):
    profiles=[]
    for i in range(2):
        user=User.objects.create_user(phone=f"+98912123971{i}")
        member=SalonMembership.objects.create(salon=salon,user=user,role=SalonMembership.Role.SPECIALIST)
        profiles.append(StaffProfile.objects.create(salon=salon,membership=member))
    own,other=profiles
    entry=CommissionEntry.objects.create(salon=salon,staff=own,base_amount_toman=1000,commission_amount_toman=400,settled_amount_toman=100,rule_snapshot={"percent":"40"})
    foreign=CommissionEntry.objects.create(salon=salon,staff=other,base_amount_toman=9999,commission_amount_toman=9999)
    CommissionSettlement.objects.create(salon=salon,staff=own,amount_toman=100,settled_at=timezone.now())
    client.force_login(own.membership.user)
    url=reverse("dashboard:specialist_section",kwargs={"section":"finance"})
    response=client.get(url,{"status":"partial"})
    assert response.status_code==200
    assert response.context["earned"]==400
    assert response.context["paid"]==100
    assert response.context["outstanding"]==300
    assert response.context["page"].paginator.count==1
    assert client.get(url,{"detail":entry.pk}).context["detail"]["rate"]=="40"
    assert client.get(url,{"detail":foreign.pk}).status_code==404
    assert client.get(url,{"tab":"settlements"}).context["page"].paginator.count==1
    assert client.post(url,{"action":"settle"}).status_code==405
