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
    initial = client.get(url)
    assert b'id="sr-dialog"' in initial.content
    assert not initial.context["modal_open"]
    assert b"data-sr-open" in initial.content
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


@pytest.mark.django_db
def test_specialist_request_time_range_saved(client, salon):
    from datetime import timedelta, time
    from django.utils import timezone
    user = User.objects.create_user(phone="+989121237892")
    member = SalonMembership.objects.create(user=user, salon=salon, role=SalonMembership.Role.SPECIALIST)
    profile = StaffProfile.objects.create(salon=salon, membership=member)
    client.force_login(user)
    url = reverse("dashboard:specialist_requests")
    day = (timezone.localdate() + timedelta(days=1)).isoformat()
    payload = {"action":"create", "kind":"leave", "description":"مرخصی ساعتی", "start_date":day, "end_date":day, "start_time":"10:30", "end_time":"12:00"}
    invalid = client.post(url, {**payload, "end_time":"09:00"})
    assert invalid.context["form"].errors
    assert not SpecialistRequest.scoped(salon).filter(staff=profile).exists()
    valid = client.post(url, payload)
    assert valid.status_code == 302
    row = SpecialistRequest.scoped(salon).get(staff=profile)
    assert row.start_time == time(10,30)
    assert row.end_time == time(12)
