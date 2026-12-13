"""Exercise the existing capability switch after a simulated trusted tier change.

Direct ORM change is test-only, not an upgrade or payment entrypoint.
"""
from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.platform_admin.models import SalonSubscription, SubscriptionPlan
from apps.salons.entitlements import entitlements_for
from apps.salons.invitations import create_invitation, accept_invitation
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile
from apps.services.models import Service
from apps.customers.models import Customer


@pytest.mark.django_db
def test_management_activation_preserves_working_owner_and_tenant(client,salon,salon_b,owner_membership):
    now=timezone.now()
    solo=SubscriptionPlan.objects.create(code="activation-solo",name="Solo",product_tier="solo")
    team=SubscriptionPlan.objects.create(code="activation-team",name="Salon",product_tier="salon")
    sub=SalonSubscription.objects.create(salon=salon,plan=solo,status="active",starts_at=now-timedelta(days=1),ends_at=now+timedelta(days=29))
    staff,_=StaffProfile.objects.get_or_create(salon=salon,membership=owner_membership)
    service=Service.objects.create(salon=salon,name="مانیکور",price_toman=100000,duration_minutes=30)
    staff.services.add(service)
    customer=Customer.objects.create(salon=salon,full_name="مشتری",phone="+989121133777")
    client.force_login(owner_membership.user)
    session=client.session
    session["active_salon_id"]=str(salon.pk)
    session.save()
    url=reverse("dashboard:management")
    before=client.get(url)
    assert before.status_code==200 and before.context["solo_navigation"]
    assert "percent" not in {link["icon"] for link in before.context["links"]}
    with pytest.raises(ValueError):
        create_invitation(salon=salon,inviter=owner_membership.user,phone="09121133778",role="receptionist")
    # Simulate the persisted outcome of a future trusted settlement only.
    sub.plan=team
    sub.save(update_fields=["plan","updated_at"])
    after=client.get(url)
    assert after.status_code==200 and not after.context["solo_navigation"]
    assert {"percent","user-plus","clipboard-check","clipboard-list"}.issubset({link["icon"] for link in after.context["links"]})
    assert entitlements_for(salon).team_commissions
    assert not entitlements_for(salon).is_solo
    staff.refresh_from_db()
    owner_membership.refresh_from_db()
    assert staff.membership_id==owner_membership.pk and owner_membership.role=="owner"
    assert staff.services.filter(pk=service.pk).exists()
    assert Customer.scoped(salon).filter(pk=customer.pk).exists()
    for phone,role in [("09121133778","receptionist"),("09121133779","specialist")]:
        invite=create_invitation(salon=salon,inviter=owner_membership.user,phone=phone,role=role)
        member=accept_invitation(invite.token,User.objects.create_user(phone=invite.phone))
        assert member.salon_id==salon.pk and member.role==role
        assert not SalonMembership.objects.filter(salon=salon_b,user=member.user).exists()
    assert StaffProfile.scoped(salon).filter(membership=owner_membership).count()==1
    assert SalonSubscription.objects.filter(salon=salon).count()==1
