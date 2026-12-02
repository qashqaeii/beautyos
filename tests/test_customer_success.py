import pytest
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from apps.platform_admin.models import PlatformActivityEvent
from apps.platform_admin.customer_success import health_snapshot


@pytest.mark.django_db
def test_health_unknown_is_not_churn(salon):
    row = next(r for r in health_snapshot() if r["salon"].pk == salon.pk)
    assert row["score"] is None
    assert row["segment"] == "unknown"
    now = timezone.now()
    PlatformActivityEvent.objects.create(salon=salon, kind=PlatformActivityEvent.Kind.APPOINTMENT_CREATED,
        occurred_at=now-timedelta(days=35), count=1)
    row = next(r for r in health_snapshot(now=now) if r["salon"].pk == salon.pk)
    assert row["segment"] == "attention"
    assert row["previous"] == 1


@pytest.mark.django_db
def test_success_dashboard_permissions(client, admin_user, owner_membership):
    url = reverse("platform_admin:customer_success")
    assert client.get(url).status_code == 302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 200
