import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import CustomerFeedback
from apps.platform_admin.feedback import feedback_metrics


@pytest.mark.django_db
def test_feedback_metrics_and_access(client, admin_user, owner_membership):
    url = reverse("platform_admin:customer_feedback")
    assert client.get(url).status_code == 302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 200
    assert feedback_metrics()["nps"] is None
    for kind, score in [("csat", 5), ("csat", 3), ("nps", 10), ("nps", 0), ("nps", 8)]:
        CustomerFeedback.objects.create(salon=owner_membership.salon, kind=kind, score=score,
            source="test", received_at=timezone.now(), recorded_by=admin_user)
    result = feedback_metrics()
    assert result["csat"] == 50
    assert result["nps"] == 0
    assert result["nps_n"] == 3
    assert result["passives"] == 1
    response = client.post(url, {"salon": str(owner_membership.salon_id), "kind": "csat", "score": 9,
        "source": "test", "received_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M")})
    assert response.status_code == 200
    assert CustomerFeedback.objects.count() == 5


@pytest.mark.django_db
def test_feedback_modal_and_passive_distribution(client, admin_user, owner_membership):
    client.force_login(admin_user)
    url=reverse("platform_admin:customer_feedback")
    CustomerFeedback.objects.create(salon=owner_membership.salon,kind="nps",score=8,source="test",received_at=timezone.now(),recorded_by=admin_user)
    response=client.get(url,{"new":"1"})
    assert response.status_code==200
    assert response.context["show_form"]
    assert response.context["metrics"]["passives"]==1
    assert response.context["metrics"]["nps"]==0


@pytest.mark.django_db
def test_unresolved_complaints_queue_includes_older_records(client, admin_user, owner_membership):
    from datetime import timedelta
    client.force_login(admin_user)
    url = reverse("platform_admin:customer_feedback")
    now = timezone.now()
    common = dict(salon=owner_membership.salon, source="test", recorded_by=admin_user, comment="test")
    old = CustomerFeedback.objects.create(**common, kind="complaint", status="review", received_at=now-timedelta(days=100))
    recent = CustomerFeedback.objects.create(**common, kind="complaint", status="new", received_at=now)
    CustomerFeedback.objects.create(**common, kind="complaint", status="closed", received_at=now)
    CustomerFeedback.objects.create(**common, kind="feature", status="new", received_at=now)
    response = client.get(url, {"scope":"complaints", "days":"7"})
    assert response.status_code == 200
    assert response.context["actions"]["complaints"] == 2
    assert {item.pk for item in response.context["page"]} == {old.pk, recent.pk}
    assert response.context["kind"] == "complaint"
    assert response.context["metrics"]["total"] == 3
    assert b"?kind=complaint" not in response.content
    legacy = client.get(url, {"kind":"complaint"})
    assert legacy.status_code == 200
    assert all(item.kind == "complaint" for item in legacy.context["page"])


def test_feedback_datetime_widget_uses_dialog_portal_and_combines_parts():
    from apps.platform_admin.feedback import FeedbackDateTimeWidget
    widget = FeedbackDateTimeWidget()
    assert widget.widgets[0].attrs["portal_target"] == "#sub-plan-dialog"
    assert widget.value_from_datadict({"received_at_0":"2026-12-04","received_at_1":"10:30"}, {}, "received_at") == "2026-12-04T10:30"
