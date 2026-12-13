from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.finance.checkout import issue_invoice
from apps.finance.models import Invoice, Payment
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from tests.test_phase5_daily_operations import authenticate, day_case, route  # noqa: F401


@pytest.mark.django_db
def test_solo_complete_and_checkout(client, salon, owner_membership, day_case):
    customer, _, _, appointment, day = day_case
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-daily-workflow", name="Solo", product_tier="solo")
    SalonSubscription.objects.update_or_create(salon=salon, defaults={
        "plan": plan, "status": "active", "starts_at": now,
        "ends_at": now + timedelta(days=30),
    })
    authenticate(client, owner_membership)
    payload = {"origin": "solo_workspace", "after": "checkout", "day": day.isoformat()}
    endpoint = route("complete", appointment)
    home = reverse("dashboard:home") + "?day=" + day.isoformat()
    checkout = reverse("finance:checkout", args=[customer.pk]) + f"?appointment={appointment.pk}"

    assert client.get(endpoint).status_code == 405
    assert client.post(endpoint, payload).url == home
    appointment.refresh_from_db()
    assert appointment.status == Appointment.Status.PENDING
    appointment.status = Appointment.Status.CONFIRMED
    appointment.save(update_fields=["status"])
    assert client.post(endpoint, payload).url == checkout
    appointment.refresh_from_db()
    assert appointment.status == Appointment.Status.COMPLETED
    completed_at = appointment.completed_at
    assert client.post(endpoint, payload).url == checkout
    appointment.refresh_from_db()
    assert appointment.completed_at == completed_at
    assert not Invoice.scoped(salon).exists()
    assert not Payment.scoped(salon).exists()
    assert client.post(endpoint, {"origin": "solo_workspace"}).url == home
    response = client.get(checkout)
    assert response.status_code == 200
    assert any(row["appointment"].pk == appointment.pk and row["selected"] for row in response.context["rows"])
    invoice = issue_invoice(salon=salon, customer_id=customer.pk,
        appointment_ids=[appointment.pk], request_key=uuid4(), discount=0,
        amounts={"cash": 0, "card": 800000, "transfer": 0}, actor=owner_membership.user)
    assert client.post(endpoint, payload).url == reverse("finance:invoice_detail", args=[invoice.pk])
    assert Invoice.scoped(salon).count() == 1
    assert Payment.scoped(salon).count() == 1
