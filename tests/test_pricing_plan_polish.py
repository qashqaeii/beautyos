from django.test import SimpleTestCase
from apps.platform_admin.subscription_views import PlanForm
from apps.platform_admin.models import SubscriptionPlan

class PricingPlanFormTests(SimpleTestCase):
    def test_existing_code_is_immutable(self):
        plan = SubscriptionPlan(pk=1, code="original")
        form = PlanForm(instance=plan)
        form.cleaned_data = {"code":"changed"}
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            form.clean_code()
