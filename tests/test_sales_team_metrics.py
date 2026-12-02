import pytest
from apps.platform_admin.models import SalesLead, SalesActivity
from apps.platform_admin.sales_metrics import sales_metrics


@pytest.mark.django_db
def test_workload_and_activity_attribution_are_independent(platform_operator, owner_membership):
    lead = SalesLead.objects.create(name="lead", owner=platform_operator)
    SalesLead.objects.create(name="unassigned")
    SalesActivity.objects.create(lead=lead, author=platform_operator, kind="call", note="call")
    SalesActivity.objects.create(lead=lead, author=None, kind="note", note="system")
    report = sales_metrics()
    member = next(row for row in report["team"] if row["id"] == platform_operator.pk)
    assert member["assigned"] == 1
    assert member["active"] == 1
    assert member["calls"] == 1
    assert member["notes"] == 0
    assert report["unassigned_active"] == 1
    lead.owner = None
    lead.save()
    report = sales_metrics()
    member = next(row for row in report["team"] if row["id"] == platform_operator.pk)
    assert member["assigned"] == 0
    assert member["calls"] == 1
    assert report["unassigned_active"] == 2
