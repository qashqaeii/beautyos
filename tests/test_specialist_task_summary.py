from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile, SpecialistTask


@pytest.mark.django_db
def test_specialist_task_summary_and_create_modal(client, salon):
    profiles = []
    for index in range(2):
        user = User.objects.create_user(phone=f"+98912123658{index}")
        membership = SalonMembership.objects.create(
            salon=salon, user=user, role=SalonMembership.Role.SPECIALIST)
        profiles.append(StaffProfile.objects.create(
            salon=salon, membership=membership, display_name=f"Specialist {index}"))
    today = timezone.localdate()
    for title, done, day in [
        ("today", False, today), ("done", True, today),
        ("late", False, today-timedelta(days=1)),
        ("future", False, today+timedelta(days=1)),
    ]:
        SpecialistTask.objects.create(salon=salon, staff=profiles[0],
                                      title=title, completed=done, due_date=day)
    SpecialistTask.objects.create(salon=salon, staff=profiles[1],
                                  title="private-other", completed=True, due_date=today)
    client.force_login(profiles[0].membership.user)
    url = reverse("dashboard:specialist_section", kwargs={"section": "tasks"})
    for params in ({}, {"modal": "create"}, {"status": "completed"}):
        response = client.get(url, params)
        assert response.status_code == 200
        assert response.context["stats"] == {"total": 4, "today": 1, "completed": 1, "overdue": 1}
        assert b"private-other" not in response.content
        if params.get("modal"):
            assert response.context["modal"] == "create"
            assert b'id="st-dialog"' in response.content
        if params.get("status"):
            assert response.context["page"].paginator.count == 1

    response = client.get(url, {"day":today.isoformat()})
    assert response.context["page"].paginator.count == 2
    assert len(response.context["week"]) == 7
    assert next(d for d in response.context["week"] if d["today"])["count"] == 1
    assert client.get(url, {"priority":"high"}).context["page"].paginator.count == 0
    assert client.get(url, {"kind":"personal"}).context["page"].paginator.count == 4
    assert client.get(url, {"kind":"customer"}).context["page"].paginator.count == 0
