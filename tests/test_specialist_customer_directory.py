from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.services.models import Service


@pytest.mark.django_db
def test_customer_directory_and_history_are_personal(client, salon):
    profiles = []
    for i in range(2):
        user = User.objects.create_user(phone=f"+98912123459{i}")
        member = SalonMembership.objects.create(user=user, salon=salon, role=SalonMembership.Role.SPECIALIST)
        profiles.append(StaffProfile.objects.create(salon=salon, membership=member, display_name=f"متخصص {i}"))
    service = Service.objects.create(salon=salon, name="کوتاهی", duration_minutes=30, price_toman=100)
    customers = [Customer.objects.create(salon=salon, full_name=f"مشتری {i}", phone=f"0912123459{i}") for i in range(2)]
    now = timezone.now() - timedelta(hours=2)
    for i, profile in enumerate(profiles):
        Appointment.objects.create(salon=salon, staff=profile, customer=customers[i], service=service,
            start_at=now, end_at=now+timedelta(minutes=30), price_toman=100, status=Appointment.Status.COMPLETED,
            specialist_notes=f"private-note-{i}")
    client.force_login(profiles[0].membership.user)
    url = reverse("dashboard:specialist_section", kwargs={"section":"customers"})
    response = client.get(url, {"staff":profiles[1].pk})
    assert response.status_code == 200
    assert response.context["stats"]["total"] == 1
    assert response.context["page"].object_list[0]["customer_id"] == customers[0].pk
    assert client.get(url, {"q":"مشتری 1"}).context["page"].paginator.count == 0
    assert client.get(url, {"status":"unserved"}).context["page"].paginator.count == 0
    history = client.get(url, {"history":customers[0].pk})
    assert history.status_code == 200
    assert history.context["history_customer"]["customer_id"] == customers[0].pk
    assert history.context["history_customer"]["visits"] == 1
    assert history.context["history_page"].paginator.count == 1
    assert client.get(url, {"history": "invalid"}).status_code == 404
    assert b"private-note-0" in history.content
    assert b"private-note-1" not in history.content
    assert client.get(url, {"history":customers[1].pk}).status_code == 404
