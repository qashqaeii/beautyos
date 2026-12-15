import pytest
from django.urls import reverse
from apps.finance.dashboard import finance_dashboard
from apps.finance.services import parse_finance_range
from django.test import RequestFactory

@pytest.mark.django_db
def test_finance_overview_payment_filter_does_not_change_totals(client,salon,owner_membership):
    client.force_login(owner_membership.user)
    url=reverse("finance:overview")
    normal=client.get(url)
    filtered=client.get(url,{"payment_q":"unlikelyname","payment_method":"card"})
    assert normal.status_code==filtered.status_code==200
    assert normal.context["dashboard"]["total_earned"]==filtered.context["dashboard"]["total_earned"]
    assert normal.context["dashboard"]["operating_estimate"]==filtered.context["dashboard"]["operating_estimate"]
    assert filtered.context["payment_page"].paginator.count==0
