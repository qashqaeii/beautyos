from datetime import time, timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile, StaffWorkHours, StaffTimeOff, SpecialistRequest


@pytest.mark.django_db
def test_weekly_hours_distinguish_missing_closed_and_private_rows(client, salon):
    profiles = []
    for index in range(2):
        user = User.objects.create_user(phone=f"+98912123788{index}")
        member = SalonMembership.objects.create(salon=salon, user=user, role=SalonMembership.Role.SPECIALIST)
        profiles.append(StaffProfile.objects.create(salon=salon, membership=member))
    own, other = profiles
    StaffWorkHours.objects.create(salon=salon, staff=own, weekday=0, start_time=time(12), end_time=time(20,30))
    StaffWorkHours.objects.create(salon=salon, staff=own, weekday=1, start_time=time(9), end_time=time(17), is_closed=True)
    StaffWorkHours.objects.create(salon=salon, staff=other, weekday=2, start_time=time(9), end_time=time(17))
    today = timezone.localdate()
    StaffTimeOff.objects.create(salon=salon, staff=own, start_date=today, end_date=today+timedelta(days=1))
    StaffTimeOff.objects.create(salon=salon, staff=other, start_date=today, end_date=today, reason="private-other")
    SpecialistRequest.objects.create(salon=salon, staff=own, kind="leave", description="leave")
    client.force_login(own.membership.user)
    url = reverse("dashboard:specialist_section", kwargs={"section":"hours"})
    response = client.get(url, {"staff":other.pk})
    assert response.status_code == 200
    assert len(response.context["days"]) == 7
    assert [d["state"] for d in response.context["days"]] == ["working","closed"]+["missing"]*5
    assert response.context["week_duration"] == "08:30"
    assert response.context["working_days"] == 1
    assert response.context["leave_count"] == 1
    assert response.context["pending_count"] == 1
    assert b"private-other" not in response.content
    assert client.post(url, {"action":"edit"}).status_code == 405
