from datetime import timedelta
from uuid import uuid4
import pytest
from apps.platform_admin.models import SubscriptionPlan, PlatformSubscriptionOrder, SalonSubscription, SubscriptionPaidPeriod, SubscriptionChangeLog
from apps.platform_admin.subscription_settlement import settle_verified_order
from apps.platform_admin.subscription_credit import ledger_credit


@pytest.mark.django_db
def test_verified_renewals_allocate_once_and_value_remaining_periods(salon):
    plan=SubscriptionPlan.objects.create(code="ledger-solo",name="Solo",product_tier="solo",is_active=True,price_toman=900000,period_days=30)
    for i,amount in enumerate((900000,600000)):
        order=PlatformSubscriptionOrder.objects.create(salon=salon,plan=plan,request_key=uuid4(),amount_toman=amount,period_days=30)
        proof=lambda row:dict(verified=True,provider="test",reference=str(row.pk),order_id=row.pk,amount_toman=row.amount_toman)
        settle_verified_order(order_id=order.pk,verifier=proof)
        settle_verified_order(order_id=order.pk,verifier=lambda _:pytest.fail("duplicate verification"))
    sub=SalonSubscription.objects.get(salon=salon)
    periods=list(SubscriptionPaidPeriod.objects.filter(subscription=sub).order_by("starts_at"))
    assert len(periods)==2
    assert periods[0].ends_at==periods[1].starts_at
    assert ledger_credit(sub,now=sub.starts_at+timedelta(days=10))==1200000
    assert ledger_credit(sub,now=sub.starts_at+timedelta(days=40))==400000
    SubscriptionChangeLog.objects.create(subscription=sub,old_status="active",new_status="active",old_ends_at=sub.ends_at,new_ends_at=sub.ends_at,reason="manual correction",source="operator")
    assert ledger_credit(sub,now=sub.starts_at+timedelta(days=10)) is None
