import pytest
from django.utils import timezone
from apps.platform_admin.models import SalesLead
from apps.platform_admin.sales_priority import with_priority, priority_details
from apps.platform_admin.sales_views import LeadForm


@pytest.mark.django_db
def test_priority_is_bounded_and_matches_explanation(salon):
    now = timezone.now()
    lead = SalesLead.objects.create(name="test", phone="09120000000", salon=salon, stage="trial", next_followup=now)
    assert priority_details(lead, now)["score"] == 100
    assert with_priority(SalesLead.objects.all(), now).get(pk=lead.pk).priority_score == 100
    lead.stage = "won"
    lead.save()
    assert with_priority(SalesLead.objects.all(), now).get(pk=lead.pk).priority_score == 0


@pytest.mark.django_db
def test_salon_member_cannot_be_assigned(owner_membership):
    form = LeadForm()
    assert not form.fields["owner"].queryset.filter(pk=owner_membership.user_id).exists()
