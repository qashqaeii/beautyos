import pytest
from datetime import timedelta
from django.utils import timezone
from django.urls import reverse
from apps.platform_admin.models import SalesLead, SalesActivity
from apps.platform_admin.sales_automation import schedule_followups


@pytest.mark.django_db
def test_preview_and_apply_preserve_existing_schedule(admin_user):
    first=SalesLead.objects.create(name="open")
    closed=SalesLead.objects.create(name="closed",stage="lost")
    due=timezone.now()+timedelta(days=5)
    existing=SalesLead.objects.create(name="scheduled",next_followup=due)
    assert schedule_followups(min_age_days=0)["eligible"]==1
    first.refresh_from_db()
    assert first.next_followup is None
    assert schedule_followups(apply=True,min_age_days=0,owner=admin_user)["scheduled"]==1
    first.refresh_from_db()
    closed.refresh_from_db()
    existing.refresh_from_db()
    assert first.next_followup is not None and first.owner==admin_user
    assert closed.next_followup is None and existing.next_followup==due
    assert schedule_followups(apply=True,min_age_days=0)["scheduled"]==0
    assert SalesActivity.objects.filter(lead=first).count()==1


@pytest.mark.django_db
def test_sales_automation_access(client,admin_user,owner_membership):
    url=reverse("platform_admin:sales_automation")
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200
