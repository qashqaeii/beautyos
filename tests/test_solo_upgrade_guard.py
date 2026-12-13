from datetime import timedelta
from uuid import uuid4
import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.platform_admin.models import PlatformSubscriptionOrder, SalonSubscription, SubscriptionPlan
from apps.platform_admin.subscription_orders import create_pending_order
from apps.platform_admin.subscription_settlement import settle_verified_order
from apps.salons.entitlements import entitlements_for


@pytest.mark.django_db
@pytest.mark.parametrize("source,target", [("solo","salon"),("salon","solo")])
@pytest.mark.parametrize("expired", [False,True])
def test_cross_tier_order_and_legacy_pending_settlement_are_blocked(salon,source,target,expired):
    now=timezone.now()
    current=SubscriptionPlan.objects.create(code="current",name="Current",product_tier=source,is_active=True,price_toman=900000,period_days=30)
    other=SubscriptionPlan.objects.create(code="other",name="Other",product_tier=target,is_active=True,price_toman=1800000,period_days=30)
    end=now+timedelta(days=-1 if expired else 20)
    sub=SalonSubscription.objects.create(salon=salon,plan=current,status="expired" if expired else "active",starts_at=end-timedelta(days=30),ends_at=end)
    with pytest.raises(ValidationError,match="تغییر نوع پلن"):
        create_pending_order(salon=salon,plan_id=other.pk,request_key=uuid4())
    assert not PlatformSubscriptionOrder.objects.filter(salon=salon).exists()
    legacy=PlatformSubscriptionOrder.objects.create(salon=salon,plan=other,request_key=uuid4(),amount_toman=other.price_toman,period_days=30)
    with pytest.raises(ValidationError,match="تغییر نوع پلن"):
        create_pending_order(salon=salon,plan_id=other.pk,request_key=legacy.request_key)
    with pytest.raises(ValidationError,match="تغییر نوع پلن"):
        settle_verified_order(order_id=legacy.pk,verifier=lambda _:pytest.fail("Cross-tier order must not reach verifier"))
    sub.refresh_from_db()
    legacy.refresh_from_db()
    assert sub.plan_id==current.pk and sub.ends_at==end
    assert legacy.status==PlatformSubscriptionOrder.Status.PENDING
    assert entitlements_for(salon).is_solo==(source=="solo")


@pytest.mark.django_db
def test_same_tier_purchase_remains_available(salon,owner_membership):
    now=timezone.now()
    current=SubscriptionPlan.objects.create(code="solo-current",name="Solo",product_tier="solo",is_active=True,price_toman=900000,period_days=30)
    other=SubscriptionPlan.objects.create(code="solo-renew",name="Solo longer",product_tier="solo",is_active=True,price_toman=2000000,period_days=90)
    sub=SalonSubscription.objects.create(salon=salon,plan=current,status="active",starts_at=now-timedelta(days=10),ends_at=now+timedelta(days=20))
    order,created=create_pending_order(salon=salon,plan_id=other.pk,request_key=uuid4())
    assert created and order.status==PlatformSubscriptionOrder.Status.PENDING
    old_end=sub.ends_at
    order,changed=settle_verified_order(order_id=order.pk,verifier=lambda row:dict(verified=True,provider="test",reference="same-tier",amount_toman=row.amount_toman,order_id=row.pk))
    sub.refresh_from_db()
    assert changed and sub.plan_id==other.pk and sub.ends_at==old_end+timedelta(days=90)
