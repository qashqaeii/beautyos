from datetime import timedelta
from uuid import uuid4
import pytest
from apps.platform_admin.models import SubscriptionPlan, PlatformSubscriptionOrder, SalonSubscription, SubscriptionPaidPeriod, SubscriptionChangeLog
from apps.platform_admin.subscription_settlement import settle_verified_order
from apps.platform_admin.credit_reconciliation import reconcile_credit

@pytest.mark.django_db
def test_missing_legacy_periods_are_reported_not_written(salon):
    plan=SubscriptionPlan.objects.create(code="reconcile-solo",name="Solo",product_tier="solo",is_active=True,price_toman=900000,period_days=30)
    for amount in (900000,600000):
        order=PlatformSubscriptionOrder.objects.create(salon=salon,plan=plan,request_key=uuid4(),amount_toman=amount,period_days=30)
        settle_verified_order(order_id=order.pk,verifier=lambda row:dict(verified=True,provider="test",reference=str(row.pk),order_id=row.pk,amount_toman=row.amount_toman))
    sub=SalonSubscription.objects.get(salon=salon)
    now=sub.starts_at+timedelta(days=10)
    assert reconcile_credit(sub,now=now)["status"]=="matched"
    SubscriptionPaidPeriod.objects.filter(subscription=sub).delete()
    report=reconcile_credit(sub,now=now)
    assert report["status"]=="reconstructable"
    assert report["credit_toman"]==1200000 and report["missing_count"]==2
    assert not SubscriptionPaidPeriod.objects.filter(subscription=sub).exists()
    SubscriptionChangeLog.objects.create(subscription=sub,old_status="active",new_status="active",old_ends_at=sub.ends_at,new_ends_at=sub.ends_at,reason="manual correction",source="operator")
    assert reconcile_credit(sub,now=now)["credit_toman"] is None
