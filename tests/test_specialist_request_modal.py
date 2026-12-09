import pytest
from django.urls import reverse
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile, SpecialistRequest

@pytest.mark.django_db
def test_specialist_request_create_modal(client, salon):
    user = User.objects.create_user(phone="+989121237891")
    member = SalonMembership.objects.create(user=user, salon=salon, role=SalonMembership.Role.SPECIALIST)
    profile = StaffProfile.objects.create(salon=salon, membership=member)
    client.force_login(user)
    url = reverse("dashboard:specialist_requests")
    assert b'id="sr-dialog"' not in client.get(url).content
    response = client.get(url, {"kind":"service"})
    assert response.status_code == 200
    assert response.context["modal_open"]
    assert response.context["form"]["kind"].value() == "service"
    assert b'id="sr-dialog"' in response.content
    invalid = client.post(url, {"action":"create", "kind":"service", "description":""})
    assert invalid.context["modal_open"]
    assert invalid.context["form"].errors
    valid = client.post(url, {"action":"create", "kind":"service", "description":"New service"})
    assert valid.status_code == 302
    assert SpecialistRequest.scoped(salon).filter(staff=profile, kind="service").count() == 1
