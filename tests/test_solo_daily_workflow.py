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



@pytest.mark.django_db
def test_solo_reception_queue_and_invoice_modal(client, salon, owner_membership, day_case):
    customer, _, _, appointment, day = day_case
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-reception-workflow", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active",
        starts_at=now, ends_at=now + timedelta(days=30))
    authenticate(client, owner_membership)
    desk = reverse("reception:desk")
    filters = {"day": day.isoformat(), "view": "list"}
    assert client.post(route("confirm", appointment), filters).status_code == 302
    assert client.post(route("checkin", appointment), filters).status_code == 302
    waiting = client.get(desk, {**filters, "status": "waiting"})
    assert waiting.context["day_operations_summary"]["total"] == 1
    assert client.get(desk, {**filters, "status": "serving"}).context["day_operations_summary"]["total"] == 0
    assert client.post(route("start", appointment), filters).status_code == 302
    serving = client.get(desk, {**filters, "status": "serving"})
    assert serving.context["day_operations_summary"]["total"] == 1
    assert serving.context["day_operations_summary"]["serving"] == 1
    assert client.get(desk, {**filters, "status": "waiting"}).context["day_operations_summary"]["total"] == 0
    assert client.post(route("complete", appointment), filters).status_code == 302
    assert not Payment.scoped(salon).exists()
    invoice = issue_invoice(salon=salon, customer_id=customer.pk,
        appointment_ids=[appointment.pk], request_key=uuid4(), discount=0,
        amounts={"cash": 0, "card": 800000, "transfer": 0}, actor=owner_membership.user)
    detail = reverse("finance:invoice_detail", args=[invoice.pk])
    for view in ("list", "board"):
        response = client.get(desk, {**filters, "view": view})
        assert response.status_code == 200
        assert f'href="{detail}" data-reception-invoice data-receipt-open' in response.content.decode()
    assert client.get(detail, {"receipt_modal": "1"}).status_code == 200
    assert client.get(detail, {"receipt_print": "1"}).status_code == 200
    assert Payment.scoped(salon).count() == 1


@pytest.mark.django_db
def test_solo_reception_includes_guest_booking_and_commission(client, salon, owner_membership, day_case):
    from django.test import override_settings
    from apps.appointments.services.scheduling import create_appointment
    from apps.staff.guest_booking import prepare_guest_profile
    from apps.staff.models import GuestProvider, GuestVisit
    from apps.commissions.models import CommissionEntry
    customer, _, service, _, _ = day_case
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-reception-guest", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active",
        starts_at=now, ends_at=now + timedelta(days=30))
    guest = GuestProvider.objects.create(salon=salon, name="متخصص مهمان نمونه")
    guest.services.add(service)
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    start = (timezone.localtime()+timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    visit = GuestVisit.objects.create(salon=salon, guest=guest, day=start.date(), start_time=start.time(),
        end_time=(start+timedelta(hours=2)).time(), mode="percent", amount=30)
    authenticate(client, owner_membership)
    with override_settings(BEAUTYOS_GUEST_BOOKING_ENABLED=True):
        appointment = create_appointment(salon=salon, customer=customer, staff=profile,
            service=service, start=start, actor=owner_membership.user)
        assert appointment.guest_visit_id == visit.pk
        # Use the exact same desk lifecycle and accounting engine as normal visits.
        params = {"day": start.date().isoformat(), "staff": profile.pk}
        response = client.get(reverse("reception:desk"), params)
        assert response.status_code == 200
        assert response.context["day_operations"][0]["appointment"].pk == appointment.pk
        assert guest.name in response.content.decode()
        for action in ("confirm", "checkin", "start", "complete"):
            assert client.post(route(action, appointment), params).status_code == 302
        appointment.refresh_from_db()
        assert appointment.status == Appointment.Status.COMPLETED
        entry = CommissionEntry.scoped(salon).get(appointment=appointment)
        assert entry.commission_amount_toman == 240000
