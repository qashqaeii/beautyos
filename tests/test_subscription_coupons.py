from uuid import uuid4
import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.platform_admin.models import SubscriptionCoupon, SubscriptionPlan
from apps.platform_admin.subscription_orders import create_pending_order


@pytest.mark.django_db
def test_coupon_snapshot_capacity_and_retry(salon,salon_b):
    today=timezone.localdate()
    plan=SubscriptionPlan.objects.create(code="coupon-test",name="test",price_toman=1000,period_days=30,is_active=True)
    coupon=SubscriptionCoupon.objects.create(code="save",kind="percent",value=20,starts_on=today,ends_on=today,max_uses=1)
    key=uuid4()
    order,created=create_pending_order(salon=salon,plan_id=plan.pk,request_key=key,coupon_code="SAVE")
    assert created and order.amount_toman==800
    assert order.coupon_redemption.original_toman==1000
    assert create_pending_order(salon=salon,plan_id=plan.pk,request_key=key,coupon_code="save")[0].pk==order.pk
    with pytest.raises(ValidationError):
        create_pending_order(salon=salon_b,plan_id=plan.pk,request_key=uuid4(),coupon_code="save")
    order.status="canceled"
    order.save(update_fields=["status"])
    assert create_pending_order(salon=salon_b,plan_id=plan.pk,request_key=uuid4(),coupon_code="save")[0].amount_toman==800


@pytest.mark.django_db
def test_coupon_form_rejects_nonpositive_final_price():
    from apps.platform_admin.subscription_coupons import CouponForm
    today=timezone.localdate()
    plan=SubscriptionPlan.objects.create(code="preview",name="Preview",price_toman=1000,period_days=30,is_active=True)
    form=CouponForm({"code":"new","kind":"fixed","value":1000,"starts_on":today.isoformat(),"ends_on":today.isoformat(),"max_uses":1,"plan":plan.pk})
    assert not form.is_valid()
    assert "value" in form.errors
