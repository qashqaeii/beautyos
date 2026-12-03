from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.platform_admin.models import SalesLead
from apps.platform_admin.sales_priority import with_priority


@pytest.mark.django_db
def test_lead_priority_does_not_confuse_manual_score_and_followup():
    lead = SalesLead.objects.create(name="Lead", score=10, next_followup=timezone.now()-timedelta(days=1))
    row = with_priority(SalesLead.objects.filter(pk=lead.pk)).get()
    assert row.score == 10
    assert row.priority_score == 40


@pytest.mark.django_db
def test_lead_database_requires_operator(client):
    assert client.get(reverse("platform_admin:sales_list")).status_code == 302
