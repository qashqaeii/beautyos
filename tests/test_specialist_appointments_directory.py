import pytest
from datetime import timedelta
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.services.models import Service


@pytest.mark.django_db
def test_personal_appointments_filters_and_scope(client, salon):
    profiles = []
    for index in range(2):
        user = User.objects.create_user(phone=f"+98912123458{index}")
        member = SalonMembership.objects.create(user=user, salon=salon, role=SalonMembership.Role.SPECIALIST)
        profiles.append(StaffProfile.objects.create(salon=salon, membership=member, display_name=f"متخصص {index}"))
    service = Service.objects.create(salon=salon, name="کوتاهی", duration_minutes=30, price_toman=100)
    start = timezone.now()
    for index, profile in enumerate(profiles):
        customer = Customer.objects.create(salon=salon, full_name=f"مشتری {index}", phone=f"0912123458{index}")
        Appointment.objects.create(salon=salon, staff=profile, customer=customer, service=service,
            start_at=start, end_at=start+timedelta(minutes=30), price_toman=100, status=Appointment.Status.CONFIRMED)
    client.force_login(profiles[0].membership.user)
    url = reverse("dashboard:specialist_section", kwargs={"section":"appointments"})
    response = client.get(url, {"staff": profiles[1].pk, "period":"today"})
    assert response.status_code == 200
    assert response.context["stats"]["total"] == 1
    assert response.context["stats"]["confirmed"] == 1
    assert response.context["page"].object_list[0].staff_id == profiles[0].pk
    assert client.get(url, {"q":"مشتری 1"}).context["page"].paginator.count == 0
    assert client.get(url, {"status":"pending"}).context["page"].paginator.count == 0
    assert client.get(url, {"service":service.pk}).context["page"].paginator.count == 1
