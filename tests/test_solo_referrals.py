import pytest
from apps.customers.models import Customer
from apps.loyalty.models import Referral, LoyaltyPolicy
from apps.loyalty.solo_referrals import referral_summary, eligible_referrers


@pytest.mark.django_db
def test_referral_summary_scopes_and_distinguishes_incoming_outgoing(salon,salon_b):
    a,b,c=[Customer.objects.create(salon=salon,full_name=str(i),phone=f"+9891211666{i:02d}") for i in range(3)]
    x,y=[Customer.objects.create(salon=salon_b,full_name=str(i),phone=f"+9891211777{i:02d}") for i in range(2)]
    LoyaltyPolicy.objects.create(salon=salon,enabled=True,referral_points=20)
    Referral.objects.create(salon=salon,referrer=a,referred=b,points_snapshot=20,status="pending")
    Referral.objects.create(salon=salon,referrer=a,referred=c,points_snapshot=20,status="awarded")
    Referral.objects.create(salon=salon_b,referrer=x,referred=y,points_snapshot=20,status="awarded")
    assert referral_summary(salon)["awarded"]==1
    assert referral_summary(salon,a)["pending"]==1
    assert referral_summary(salon,b)["incoming"].referrer_id==a.pk
    assert not referral_summary(salon,b)["can_register"]
    assert referral_summary(salon,x) is None
    assert not eligible_referrers(salon).exists()
