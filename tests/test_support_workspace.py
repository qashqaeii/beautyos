import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.dashboard.models import ReceptionTask
from apps.salons.models import SalonMembership
from apps.salons.forms_members import InviteMemberForm
from apps.salons.permissions_policy import membership_permission_codes

@pytest.mark.django_db
def test_support_workspace_is_private(client, salon, owner_membership):
    worker = User.objects.create_user(phone="+989121234561", full_name="نیروی خدماتی")
    member = SalonMembership.objects.create(salon=salon, user=worker, role=SalonMembership.Role.SUPPORT)
    assert not membership_permission_codes(member)
    assert "support" in dict(InviteMemberForm().fields["role"].choices)
    mine = ReceptionTask.objects.create(salon=salon, creator=owner_membership.user, assignee=worker, title="نظافت سالن", due_on=timezone.localdate())
    other = ReceptionTask.objects.create(salon=salon, creator=owner_membership.user, assignee=owner_membership.user, title="وظیفه خصوصی مدیر", due_on=timezone.localdate())
    client.force_login(worker)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    url = reverse("dashboard:home")
    response = client.get(url)
    assert response.status_code == 200
    assert "نظافت سالن" in response.content.decode()
    assert "وظیفه خصوصی مدیر" not in response.content.decode()
    assert client.post(url, {"action":"complete","task":other.pk}).status_code == 404
    assert client.post(url, {"action":"complete","task":mine.pk}).status_code == 302
    mine.refresh_from_db()
    assert mine.completed_at
    for name in ("customers:list", "finance:overview", "appointments:list", "salons_members:home"):
        assert client.get(reverse(name)).status_code == 403
