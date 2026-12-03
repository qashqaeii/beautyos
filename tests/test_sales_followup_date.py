from datetime import datetime, date, time
from django.test import SimpleTestCase
from django.utils import timezone
from apps.platform_admin.sales_views import JalaliFollowupField, JalaliFollowupWidget

class SalesFollowupDateTests(SimpleTestCase):
    def test_combine_date_and_time(self):
        value=JalaliFollowupField(required=False).clean(["2026-12-03","16:30"])
        assert timezone.localtime(value).date()==date(2026,12,3)
        assert timezone.localtime(value).time()==time(16,30)
    def test_optional_and_partial(self):
        from django.core.exceptions import ValidationError
        field=JalaliFollowupField(required=False)
        assert field.clean(["",""]) is None
        with self.assertRaises(ValidationError):
            field.clean(["2026-12-03",""])
    def test_picker_stays_inside_modal(self):
        assert JalaliFollowupWidget().widgets[0].attrs["portal_target"]=="#lead-create-dialog"
