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
