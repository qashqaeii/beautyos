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


@pytest.mark.django_db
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


@pytest.mark.django_db
def test_growth_workspace_preserves_all_active_destinations(client):
    from apps.accounts.models import User
    operator = User.objects.create_superuser(phone="+989101010089", full_name="مدیر", password="growth-test")
    client.force_login(operator)
    response = client.get(reverse("platform_admin:department", kwargs={"slug":"growth"}))
    assert response.status_code == 200
    expected = {item["url"] for department in departments() if department["slug"] == "growth" for item in department["items"] if item["url"]}
    actual = [item["url"] for group in response.context["sections"] for item in group["items"]]
    assert len(actual) == len(set(actual)) == 14
    assert set(actual) == expected
    assert len(response.context["sections"]) == 5
    assert "نقشه توسعه این دپارتمان" not in response.content.decode()
    assert reverse("platform_admin:marketing_campaign_new") in response.content.decode()


@pytest.mark.django_db
def test_customer_workspace_uses_existing_routes_and_no_roadmap(client):
    from apps.accounts.models import User
    operator = User.objects.create_superuser(phone="+989101010088", full_name="مدیر", password="customer-test")
    client.force_login(operator)
    response = client.get(reverse("platform_admin:department", kwargs={"slug":"customers"}))
    assert response.status_code == 200
    assert len(response.context["kpis"]) == 6
    assert len(response.context["groups"]) == 4
    assert "نقشه توسعه این دپارتمان" not in response.content.decode()
    assert reverse("platform_admin:success_tasks") in response.content.decode()
    assert sum(row["count"] for row in response.context["health"]) == response.context["kpis"][0][1]


@pytest.mark.django_db
def test_customer_workspace_empty_actions_and_ring(client):
    from apps.accounts.models import User
    operator = User.objects.create_superuser(phone="+989101010087", full_name="مدیر", password="customer-test")
    client.force_login(operator)
    response = client.get(reverse("platform_admin:department", kwargs={"slug":"customers"}))
    assert response.status_code == 200
    assert all(a[1] > 0 for a in response.context["action_rows"])
    assert abs(sum(h["arc"] for h in response.context["health"]) - (100 if response.context["health_total"] else 0)) < 0.001


@pytest.mark.django_db
def test_finance_workspace_uses_ledger_totals_and_existing_destinations(client, admin_user):
    from apps.platform_admin.saas_finance import finance_metrics
    client.force_login(admin_user)
    response = client.get(reverse("platform_admin:department", kwargs={"slug": "finance"}), {"days": "7"})
    assert response.status_code == 200
    assert response.context["days"] == 7
    report = finance_metrics(days=7)
    cards = response.context["kpis"]
    assert [row[1] for row in cards] == [report["net_receipts"], report["costs"]["total"], report["net_recorded_cash"], report["health"]["valid_active"], report["health"]["expiring_soon"], report["mrr"]]
    assert len(response.context["groups"]) == 4
    assert all(row[1] > 0 for row in response.context["actions"])
    assert "نقشه توسعه این دپارتمان" not in response.content.decode()
    assert reverse("platform_admin:saas_finance") in response.content.decode()
    assert all(link.startswith("/control/") for _, _, links in response.context["groups"] for _, link in links)


@pytest.mark.django_db
def test_content_workspace_does_not_duplicate_search_performance(client, admin_user, settings):
    from apps.platform_admin.models import SEOReportRow
    from apps.platform_admin.google_reporting import TOTAL, EVIDENCE
    from django.utils import timezone
    from datetime import timedelta
    settings.BEAUTYOS_GSC_PROPERTY = "example"
    settings.BEAUTYOS_SEO_ORIGIN = ""
    client.force_login(admin_user)
    url = reverse("platform_admin:department", kwargs={"slug":"content"})
    SEOReportRow.objects.create(source="gsc", property_key="example", day=timezone.localdate()-timedelta(days=3), path=TOTAL, visits=50, impressions=100, position=5, evidence=EVIDENCE)
    response = client.get(url, {"property":"example", "days":"7"})
    assert response.status_code == 200
    assert len(response.context["kpis"]) == 4
    assert "series" not in response.context
    assert "روند عملکرد ارگانیک" not in response.content.decode()
    assert "نقشه توسعه این دپارتمان" not in response.content.decode()
    assert reverse("platform_admin:article_new") in response.content.decode()
    assert reverse("platform_admin:seo_dashboard") in response.content.decode()
    dashboard = client.get(reverse("platform_admin:seo_dashboard"))
    assert dashboard.status_code == 200
    assert dashboard.context["cards"][0][1] == 50
    assert all("seo/audit/" not in row[2] for row in dashboard.context["actions"])
