from datetime import timedelta
from uuid import uuid4
import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription, PlatformSubscriptionOrder, SubscriptionChangeLog
from apps.platform_admin.upgrade_drafts import create_upgrade_draft
from apps.platform_admin.upgrade_settlement import inspect_upgrade_settlement, settle_upgrade


@pytest.mark.django_db
def test_preflight_never_consumes_credit_or_activates_plan(salon, salon_b, owner_membership):
    now=timezone.now()
    source=SubscriptionPlan.objects.create(code="preflight-solo",name="Solo",product_tier="solo")
    target=SubscriptionPlan.objects.create(code="preflight-salon",name="Salon",product_tier="salon",is_active=True,price_toman=100000,period_days=30)
    sub=SalonSubscription.objects.create(salon=salon,plan=source,status="expired",starts_at=now-timedelta(days=31),ends_at=now-timedelta(days=1))
    draft,_=create_upgrade_draft(salon=salon,membership=owner_membership,target_plan_id=target.pk,request_key=uuid4())
    args=dict(salon=salon,membership=owner_membership,draft_id=draft.pk)
    assert not inspect_upgrade_settlement(**args)["can_settle"]
    for _ in range(2):
        with pytest.raises(ValidationError, match="هنوز فعال"):
            settle_upgrade(**args)
    with pytest.raises(ValidationError):
        inspect_upgrade_settlement(**{**args,"salon":salon_b})
    sub.refresh_from_db()
    draft.refresh_from_db()
    assert sub.plan_id==source.pk and draft.canceled_at is None
    assert not PlatformSubscriptionOrder.objects.filter(salon=salon).exists()
    assert not SubscriptionChangeLog.objects.filter(subscription=sub).exists()
    draft.expires_at=now-timedelta(seconds=1)
    draft.save(update_fields=["expires_at"])
    with pytest.raises(ValidationError,match="منقضی"):
        inspect_upgrade_settlement(**args)
