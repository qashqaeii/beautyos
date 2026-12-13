from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.customers.models import Customer
from apps.customers.queries import filter_customers
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription


@pytest.mark.django_db
def test_solo_customer_profile_and_partial_phone(client, salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-crm-test", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    customer = Customer.objects.create(salon=salon, full_name="سارا احمدی", phone="+989121234567")
    assert filter_customers(salon, q="۴۵۶۷").filter(pk=customer.pk).exists()
    assert filter_customers(salon, q="احمدی سارا").filter(pk=customer.pk).exists()
    client.force_login(owner_membership.user)
    session=client.session
    session["active_salon_id"]=str(salon.pk)
    session.save()
    response=client.get(reverse("customers:detail", kwargs={"pk":customer.pk}))
    assert response.status_code == 200
    assert response.context["solo_crm"]
    assert response.context["solo_balance"] == 0
    assert response.context["appointment_form"] is not None
    assert "customers/partials/solo_customer_history.html" in [t.name for t in response.templates]
