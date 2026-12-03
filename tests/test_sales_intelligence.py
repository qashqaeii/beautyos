import pytest
from apps.platform_admin.sales_metrics import sales_metrics
from apps.platform_admin.models import SalesLead


@pytest.mark.django_db
def test_sales_intelligence_empty_denominators():
    data = sales_metrics()
    assert data["win_rate"] is None
    assert data["mature_conversion"] is None
    assert data["cycle_days"] is None
    assert data["average_order"] is None
    assert sum(p["amount"] for p in data["points"]) == 0


@pytest.mark.django_db
def test_sales_intelligence_closed_stage_not_revenue():
    SalesLead.objects.create(name="Won",stage="won")
    SalesLead.objects.create(name="Lost",stage="lost")
    data = sales_metrics()
    assert data["win_rate"] == 50
    assert data["receipts"] == 0
    assert data["average_order"] is None
