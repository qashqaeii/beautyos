import pytest
from apps.platform_admin.models import PlatformWorkflow, CustomerSuccessTask
from apps.platform_admin.platform_workflows import run_workflow


@pytest.mark.django_db
def test_preview_disabled_apply_and_dedup(salon):
    salon.settings.onboarding_completed_at = None
    salon.settings.save(update_fields=["onboarding_completed_at"])
    workflow = PlatformWorkflow.objects.create(name="test",trigger="onboarding",note="test")
    assert run_workflow(workflow.pk)["eligible"] == 1
    assert run_workflow(workflow.pk,apply=True)["created"] == 0
    workflow.is_active=True
    workflow.save()
    assert run_workflow(workflow.pk,apply=True)["created"] == 1
    assert run_workflow(workflow.pk,apply=True)["created"] == 0
    assert CustomerSuccessTask.objects.filter(salon=salon).count() == 1
