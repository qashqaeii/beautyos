import pytest
from apps.platform_admin.models import SubscriptionPlan
from apps.platform_admin.subscription_views import PlanForm


@pytest.mark.django_db
def test_legacy_plan_defaults_to_salon():
    plan = SubscriptionPlan.objects.create(code="legacy-test", name="Existing")
    assert plan.product_tier == SubscriptionPlan.ProductTier.SALON


@pytest.mark.django_db
def test_solo_plan_is_distinct_and_not_published_by_default():
    plan = SubscriptionPlan.objects.create(code="solo-test", name="متخصص مستقل", product_tier="solo")
    assert plan.product_tier == SubscriptionPlan.ProductTier.SOLO
    assert not plan.is_active


@pytest.mark.django_db
def test_plan_form_accepts_solo():
    form = PlanForm({"code":"solo-form-test","name":"متخصص مستقل","product_tier":"solo",
                     "price_toman":100000,"period_days":30,"trial_days":0})
    assert form.is_valid(), form.errors
    assert form.save().product_tier == "solo"
