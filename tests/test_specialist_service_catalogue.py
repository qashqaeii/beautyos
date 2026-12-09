from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile, SpecialistRequest
from apps.services.models import Service, ServiceCategory
from apps.customers.models import Customer
from apps.appointments.models import Appointment


@pytest.mark.django_db
def test_personal_services_separate_assignments_from_history(client, salon, salon_b):
    user = User.objects.create_user(phone="+989121236790")
    member = SalonMembership.objects.create(user=user, salon=salon, role=SalonMembership.Role.SPECIALIST)
    profile = StaffProfile.objects.create(salon=salon, membership=member, display_name="متخصص")
    cat = ServiceCategory.objects.create(salon=salon, name="مو")
    active = Service.objects.create(salon=salon, name="کوتاهی", category=cat)
    past = Service.objects.create(salon=salon, name="میکاپ")
    foreign = Service.objects.create(salon=salon_b, name="foreign-secret")
    profile.services.add(active, foreign)
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121236791")
    now = timezone.now()
    Appointment.objects.create(salon=salon, staff=profile, service=past, customer=customer,
        start_at=now, end_at=now+timedelta(minutes=30), status=Appointment.Status.COMPLETED, price_toman=0)
    SpecialistRequest.objects.create(salon=salon, staff=profile, kind=SpecialistRequest.Kind.SERVICE, description="افزودن خدمت")
    client.force_login(user)
    url = reverse("dashboard:specialist_section", kwargs={"section": "services"})
    response = client.get(url)
    assert response.status_code == 200
    assert response.context["stats"]["active"] == 1
    assert response.context["stats"]["categories"] == 1
    assert response.context["stats"]["pending"] == 1
    assert response.context["cards"][0]["service"] == active
    assert response.context["history_page"].object_list[0]["service_id"] == past.pk
    assert b"foreign-secret" not in response.content
    assert client.get(url, {"q":"میکاپ"}).context["page"].paginator.count == 0
    assert client.get(url, {"category":cat.pk}).context["page"].paginator.count == 1
    profile.services.remove(active)
    empty = client.get(url)
    assert empty.context["stats"]["active"] == 0
    assert empty.context["history_page"].paginator.count == 1
    assert client.post(url, {"action":"edit"}).status_code == 405
