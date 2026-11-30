import pytest
from django.urls import reverse
from apps.platform_admin.department_catalog import DEPARTMENTS, departments
from apps.platform_admin.department_views import UTMForm
from urllib.parse import urlsplit, parse_qs


def test_department_catalog_has_unique_slugs_and_real_routes():
    assert len(DEPARTMENTS) == 11
    assert len({row[0] for row in DEPARTMENTS}) == 11
    for department in departments():
        assert department["url"].startswith("/control/")
        assert all(item["url"] is None or item["url"].startswith("/control/") for item in department["items"])


def test_utm_builder_preserves_other_parameters_and_replaces_tags():
    form = UTMForm({"url":"https://example.com/page?x=1&utm_source=old#top","source":"instagram","medium":"social","campaign":"launch"})
    assert form.is_valid(), form.errors
    parts = urlsplit(form.build())
    assert parse_qs(parts.query) == {"x":["1"],"utm_source":["instagram"],"utm_medium":["social"],"utm_campaign":["launch"]}
    assert parts.fragment == "top"


@pytest.mark.django_db
def test_department_requires_platform_operator(client):
    url = reverse("platform_admin:department", kwargs={"slug":"finance"})
    assert client.get(url).status_code == 302
    assert client.get(reverse("platform_admin:utm_builder")).status_code == 302
