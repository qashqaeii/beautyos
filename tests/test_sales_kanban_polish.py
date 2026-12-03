from django.test import SimpleTestCase, RequestFactory
from django.core.exceptions import PermissionDenied
from types import SimpleNamespace
from apps.platform_admin.sales_views import sales_board


class KanbanAccessTests(SimpleTestCase):
    def test_filtered_board_still_requires_operator(self):
        request = RequestFactory().get("/?followup=stale&closed=1")
        request.user = SimpleNamespace(is_authenticated=True,is_active=True,is_superuser=False)
        with self.assertRaises(PermissionDenied):
            sales_board(request)
