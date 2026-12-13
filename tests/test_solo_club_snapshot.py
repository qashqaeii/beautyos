import pytest
from apps.customers.models import Customer
from apps.loyalty.models import LoyaltyAccount, LoyaltyReward, LoyaltyPolicy, ledger_add_points, ledger_redeem_points
from apps.loyalty.solo import customer_club_snapshot, solo_club_summary


@pytest.mark.django_db
def test_solo_club_snapshot_reuses_ledger_and_excludes_other_tenants(salon, salon_b):
    c=Customer.objects.create(salon=salon,full_name="عضو",phone="+989121133001")
    other=Customer.objects.create(salon=salon_b,full_name="دیگر",phone="+989121133002")
    assert customer_club_snapshot(salon,c)=={"account":None}
    assert not LoyaltyAccount.scoped(salon).exists()
    ledger_add_points(salon=salon,customer=c,points=260)
    ledger_redeem_points(salon=salon,customer=c,points=10)
    ledger_add_points(salon=salon_b,customer=other,points=900)
    LoyaltyReward.objects.create(salon=salon,title="جایزه",points_cost=200)
    LoyaltyReward.objects.create(salon=salon,title="جایزه دیگر",points_cost=100,is_active=False)
    LoyaltyReward.objects.create(salon=salon_b,title="خارجی",points_cost=10)
    LoyaltyPolicy.objects.create(salon=salon,enabled=True)
    snapshot=customer_club_snapshot(salon,c)
    assert snapshot["account"].points_balance==250
    assert snapshot["tier"].key=="silver"
    assert snapshot["remaining"]==250
    assert snapshot["affordable_count"]==1
    assert [row["signed"] for row in snapshot["transactions"]]==[-10,260]
    assert customer_club_snapshot(salon,other) is None
    assert solo_club_summary(salon)["members"]==1
    assert solo_club_summary(salon)["enabled"]
    c.is_deleted=True
    c.save(update_fields=["is_deleted"])
    assert solo_club_summary(salon)["members"]==0
