from django.test import SimpleTestCase, RequestFactory
from django.urls import reverse, resolve
from django.core.exceptions import PermissionDenied
from types import SimpleNamespace
from apps.platform_admin import sales_views


class SalesWorkspaceRoutesTests(SimpleTestCase):
    def test_routes(self):
        for name, view in [("sales_board", sales_views.sales_board), ("sales_calendar", sales_views.sales_calendar)]:
            self.assertEqual(resolve(reverse("platform_admin:"+name)).func, view)

    def test_non_operator_cannot_access(self):
        for view in (sales_views.sales_board, sales_views.sales_calendar):
            request = RequestFactory().get("/")
            request.user = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=False)
            with self.assertRaises(PermissionDenied):
                view(request)

    def test_move_requires_post(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True)
        self.assertEqual(sales_views.sales_move(request, 1).status_code, 405)

    def test_invalid_stage_rejected(self):
        request = RequestFactory().post("/", {"stage":"invalid"})
        request.user = SimpleNamespace(is_authenticated=True, is_active=True, is_superuser=True)
        self.assertEqual(sales_views.sales_move(request, 1).status_code, 400)
