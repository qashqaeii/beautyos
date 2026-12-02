from uuid import uuid4
import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.platform_admin.models import PlatformSubscriptionOrder, SubscriptionPlan
from apps.platform_admin.platform_refunds import record_refund, refund_summary


@pytest.mark.django_db
def test_partial_refund_cannot_exceed_order_or_duplicate_reference(salon, admin_user):
    plan = SubscriptionPlan.objects.create(code="refund-test", name="test")
    order = PlatformSubscriptionOrder.objects.create(salon=salon, plan=plan, request_key=uuid4(),
        amount_toman=1000, period_days=30, status="verified", verified_at=timezone.now(),
        provider="test", provider_reference="refund-test")
    kwargs = dict(order_id=order.pk, refunded_on=timezone.localdate(), reason="test", actor=admin_user)
    record_refund(amount=400, reference="ref1", **kwargs)
    with pytest.raises(ValidationError):
        record_refund(amount=601, reference="ref2", **kwargs)
    with pytest.raises(ValidationError):
        record_refund(amount=100, reference="ref1", **kwargs)
    record_refund(amount=600, reference="ref2", **kwargs)
    assert refund_summary()["total"] == 1000
    order.refresh_from_db()
    assert order.status == "verified"
