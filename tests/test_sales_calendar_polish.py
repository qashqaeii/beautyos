from django.test import SimpleTestCase
from apps.platform_admin.sales_scheduling import ScheduleForm


class ScheduleDateTests(SimpleTestCase):
    def test_jalali_date_accepts_persian_digits(self):
        field=ScheduleForm.base_fields["day"]
        day=field.clean("۱۴۰۵/۰۹/۱۲")
        assert day.isoformat()=="2026-12-03"
