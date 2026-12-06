import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import CustomerSuccessTask


@pytest.mark.django_db
def test_task_completion_requires_operator_post_and_outcome(client, admin_user, owner_membership):
    task = CustomerSuccessTask.objects.create(salon=owner_membership.salon, kind="renewal",
        note="test", due_at=timezone.now(), created_by=admin_user)
    url = reverse("platform_admin:success_task_complete", args=[task.pk])
    client.force_login(owner_membership.user)
    assert client.post(url, {"outcome": "test"}).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 405
    assert client.post(url, {"outcome": ""}).status_code == 400
    assert client.post(url, {"outcome": "تماس انجام شد"}).status_code == 302
    task.refresh_from_db()
    assert task.completed_by == admin_user
    first = task.completed_at
    client.post(url, {"outcome": "overwrite"})
    task.refresh_from_db()
    assert task.completed_at == first
    assert task.outcome == "تماس انجام شد"
    assert client.get(reverse("platform_admin:success_tasks")).status_code == 200


@pytest.mark.django_db
def test_followup_workspace_modal_and_filters(client, admin_user, owner_membership):
    client.force_login(admin_user)
    url = reverse("platform_admin:success_tasks")
    task = CustomerSuccessTask.objects.create(salon=owner_membership.salon, kind="renewal", note="unique-followup", due_at=timezone.now(), created_by=admin_user)
    response = client.get(url, {"status": "overdue", "q": "unique-followup"})
    assert response.status_code == 200
    assert list(response.context["page"]) == [task]
    assert not response.context["show_form"]
    response = client.get(url, {"new": "1", "salon": str(task.salon_id)})
    assert response.context["show_form"]
    assert b'id="sub-plan-dialog"' in response.content
    response = client.get(url, {"complete": task.pk})
    assert response.context["complete"] == task


@pytest.mark.django_db
def test_followup_empty_states_and_completion_filter(client, admin_user, owner_membership):
    client.force_login(admin_user)
    url = reverse("platform_admin:success_tasks")
    response = client.get(url)
    assert not response.context["has_tasks"]
    assert not response.context["filters_active"]
    task = CustomerSuccessTask.objects.create(salon=owner_membership.salon, kind="renewal", note="followup", due_at=timezone.now(), created_by=admin_user)
    response = client.get(url, {"q": "no-match"})
    assert response.context["has_tasks"]
    assert response.context["filters_active"]
    assert not response.context["page"].object_list
    response = client.post(reverse("platform_admin:success_task_complete", args=[task.pk]) + "?status=overdue", {"outcome":"done"})
    assert response.url == url + "?status=overdue"
