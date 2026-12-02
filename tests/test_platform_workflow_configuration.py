import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import PlatformWorkflow, CustomerSuccessTask
from apps.platform_admin.platform_workflows import run_workflow


@pytest.mark.django_db
def test_workflow_audience_limit_and_owner(salon, salon_b, admin_user):
    for item in (salon,salon_b):
        item.settings.onboarding_completed_at=None
        item.settings.save(update_fields=["onboarding_completed_at"])
    workflow=PlatformWorkflow.objects.create(name="test", trigger="onboarding", note="test",
        audience="paid", is_active=True, batch_limit=1, due_days=3, owner=admin_user)
    assert run_workflow(workflow.pk)["eligible"]==0
    workflow.audience="unpaid"
    workflow.save()
    assert run_workflow(workflow.pk,apply=True)["created"]==1
    task=CustomerSuccessTask.objects.get()
    assert task.owner==admin_user
    assert (task.due_at-timezone.now()).total_seconds()>2*86400
    assert run_workflow(workflow.pk,apply=True)["created"]==1
    assert run_workflow(workflow.pk,apply=True)["created"]==0


@pytest.mark.django_db
def test_active_workflow_cannot_be_edited(client,admin_user):
    workflow=PlatformWorkflow.objects.create(name="test",trigger="onboarding",note="test",is_active=True)
    client.force_login(admin_user)
    assert client.get(reverse("platform_admin:platform_workflow_edit",args=[workflow.pk])).status_code==400
