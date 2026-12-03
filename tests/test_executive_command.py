from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.platform_admin.executive_command import executive_snapshot
from apps.platform_admin.models import SalesLead


@pytest.mark.django_db
def test_command_empty_metrics_are_not_invented():
    data = executive_snapshot(days=7)
    assert data["finance"]["mrr"] is None
    assert data["delta"] is None
    assert data["north"] == 0
    assert data["funnel"]["conversion"] is None
    assert sum(p["amount"] for p in data["points"]) == 0
    assert all(a["count"] > 0 for a in data["actions"])
    with pytest.raises(ValueError):
        executive_snapshot(days=8)


@pytest.mark.django_db
def test_command_route_requires_operator(client):
    assert client.get(reverse("platform_admin:department", kwargs={"slug":"command"})).status_code == 302
