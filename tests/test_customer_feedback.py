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
