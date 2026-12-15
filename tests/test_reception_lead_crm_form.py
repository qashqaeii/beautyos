import pytest
from apps.dashboard.reception_leads import LeadForm


@pytest.mark.django_db
def test_lead_crm_optional_fields():
    form = LeadForm({"name":"متقاضی عروس","phone":"09120000000","source":"instagram","requested_service":"میکاپ عروس","budget_toman":"12000000","quoted_price_toman":"15000000"})
    assert form.is_valid(), form.errors
    lead = form.save(commit=False)
    assert lead.budget_toman == 12000000
    assert lead.quoted_price_toman == 15000000


@pytest.mark.django_db
def test_negative_budget_rejected():
    form = LeadForm({"name":"متقاضی","phone":"09120000000","source":"phone","requested_service":"میکاپ","budget_toman":"-1"})
    assert not form.is_valid()
    assert "budget_toman" in form.errors
