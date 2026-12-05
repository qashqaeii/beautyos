import pytest
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from apps.platform_admin.models import SupportTicket
from apps.platform_admin.support_center import sla_status


@pytest.mark.django_db
def test_first_public_reply_only(client,admin_user,salon):
    ticket=SupportTicket.objects.create(salon=salon,title="test")
    client.force_login(admin_user)
    url=reverse("platform_admin:ticket_reply",args=[ticket.pk])
    client.post(url,{"body":"internal","is_internal":"on"})
    ticket.refresh_from_db()
    assert ticket.first_staff_reply_at is None
    client.post(url,{"body":"public reply"})
    ticket.refresh_from_db()
    first=ticket.first_staff_reply_at
    assert first is not None
    client.post(url,{"body":"second reply"})
    ticket.refresh_from_db()
    assert ticket.first_staff_reply_at==first
    assert sla_status(ticket,timezone.now())=="met"


@pytest.mark.django_db
@pytest.mark.parametrize("route",["support_center","support_knowledge"])
def test_access(client,admin_user,owner_membership,route):
    url=reverse("platform_admin:"+route)
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200


def test_response_minutes_uses_observed_samples():
    from types import SimpleNamespace
    from apps.platform_admin.support_center import response_minutes
    now=timezone.now()
    tickets=[SimpleNamespace(created_at=now-timedelta(minutes=20),first_staff_reply_at=now),
             SimpleNamespace(created_at=now,first_staff_reply_at=None)]
    assert response_minutes(tickets,"first_staff_reply_at",now)==(20,1)
    assert response_minutes([],"first_staff_reply_at",now)==(None,0)


@pytest.mark.django_db
def test_support_queue_unassigned_filter(client,admin_user,salon):
    SupportTicket.objects.create(salon=salon,title="Unassigned")
    SupportTicket.objects.create(salon=salon,title="Assigned",assigned_to=admin_user)
    client.force_login(admin_user)
    response=client.get(reverse("platform_admin:support_center"),{"scope":"unassigned"})
    assert response.status_code==200
    assert response.context["page"].paginator.count==1
    assert response.context["rows"][0]["ticket"].title=="Unassigned"
