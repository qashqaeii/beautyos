from datetime import timedelta
from uuid import uuid4
import pytest
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription, PlatformSubscriptionOrder
from apps.platform_admin.upgrade_drafts import create_upgrade_draft, draft_is_current


@pytest.mark.django_db
def test_draft_retry_supersede_and_price_change(salon,owner_membership):
    now=timezone.now()
    source=SubscriptionPlan.objects.create(code="draft-solo",name="Solo",product_tier="solo")
    target=SubscriptionPlan.objects.create(code="draft-salon",name="Salon",product_tier="salon",price_toman=100000,period_days=30,is_active=True)
    sub=SalonSubscription.objects.create(salon=salon,plan=source,status="expired",starts_at=now-timedelta(days=31),ends_at=now-timedelta(days=1))
    args=dict(salon=salon,membership=owner_membership,target_plan_id=target.pk)
    key=uuid4()
    draft,created=create_upgrade_draft(**args,request_key=key)
    assert created and draft.payable_toman==100000 and draft_is_current(draft)
    again,created=create_upgrade_draft(**args,request_key=key)
    assert again.pk==draft.pk and not created
    new,_=create_upgrade_draft(**args,request_key=uuid4())
    draft.refresh_from_db()
    assert not draft_is_current(draft)
    target.price_toman=200000
    target.save(update_fields=["price_toman"])
    assert not draft_is_current(new)
    with pytest.raises(ValidationError):
        create_upgrade_draft(**args,request_key=key)
    assert not PlatformSubscriptionOrder.objects.filter(salon=salon).exists()
    sub.refresh_from_db()
    assert sub.plan_id==source.pk
