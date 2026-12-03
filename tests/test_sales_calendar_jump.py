from django.test import SimpleTestCase
from apps.platform_admin.marketing_campaigns import JalaliDateField

class CalendarJumpDateTests(SimpleTestCase):
    def test_past_jalali_date(self):
        self.assertEqual(JalaliDateField().clean("۱۴۰۴/۰۹/۱۲").isoformat(),"2025-12-03")
