from django.test import SimpleTestCase
from apps.platform_admin.subscription_audit import safe_csv, describe
from types import SimpleNamespace


class SubscriptionAuditTests(SimpleTestCase):
    def test_csv_formula_escaped(self):
        for value in ("=1+1", "  +1", "@SUM(A1)", "-2", "\tdata"):
            self.assertTrue(safe_csv(value).startswith("'"))
        self.assertEqual(safe_csv("سالن رز"), "سالن رز")

    def test_state_transition_not_inferred_as_payment(self):
        row = SimpleNamespace(old_status="trial", new_status="active", old_ends_at=1,
            new_ends_at=2, source="operator", actor_id=None, actor=None)
        self.assertEqual(describe(row).event_label, "تغییر وضعیت و اعتبار")
        self.assertEqual(row.actor_label, "ثبت نشده")
