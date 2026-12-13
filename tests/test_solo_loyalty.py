import pytest
from apps.customers.models import Customer
from apps.loyalty.models import LoyaltyAccount, LoyaltyPolicy, LoyaltyReward, ledger_add_points
from apps.loyalty.solo import solo_club_summary, solo_customer_loyalty


@pytest.mark.django_db
def test_solo_club_reads_existing_ledger_and_isolates_customers(salon, salon_b):
    a=Customer.objects.create(salon=salon,full_name="الف",phone="+989121234501")
    b=Customer.objects.create(salon=salon_b,full_name="ب",phone="+989121234502")
    c=Customer.objects.create(salon=salon,full_name="ج",phone="+989121234503")
    LoyaltyPolicy.objects.create(salon=salon,enabled=True,visit_points=10)
    ledger_add_points(salon=salon,customer=a,points=220)
    ledger_add_points(salon=salon_b,customer=b,points=900)
    LoyaltyReward.objects.create(salon=salon,title="پاداش",points_cost=100)
    LoyaltyReward.objects.create(salon=salon_b,title="دیگر",points_cost=10)
    assert solo_club_summary(salon)["members"]==1
    data=solo_customer_loyalty(salon,a)
    assert data["points"]==220 and data["tier"].key=="silver"
    assert data["remaining"]==280 and data["affordable_count"]==1
    assert data["recent"][0]["signed"]==220
    assert solo_customer_loyalty(salon,b) is None
    assert solo_customer_loyalty(salon,c)["account"] is None
    assert LoyaltyAccount.scoped(salon).count()==1
    a.is_deleted=True
    a.save(update_fields=["is_deleted"])
    assert solo_club_summary(salon)["members"]==0
