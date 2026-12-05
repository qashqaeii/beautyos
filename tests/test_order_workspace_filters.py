from django.test import SimpleTestCase
from apps.platform_admin.order_workspace import OrderFilters

class OrderFilterTests(SimpleTestCase):
    def test_reversed_dates_rejected(self):
        self.assertFalse(OrderFilters({"start":"2026-12-05","end":"2026-12-01"}).is_valid())
    def test_unknown_status_rejected(self):
        self.assertFalse(OrderFilters({"order_status":"failed"}).is_valid())
    def test_recovery_filter(self):
        self.assertTrue(OrderFilters({"order_status":"recovery"}).is_valid())
