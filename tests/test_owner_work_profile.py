import pytest
from django.urls import reverse
from apps.staff.owner_profile import activate_owner_profile
from apps.staff.models import StaffProfile
from apps.salons.models import SalonMembership
from django.core.exceptions import PermissionDenied
from apps.accounts.models import User


@pytest.mark.django_db
def test_activation_preserves_owner_and_is_idempotent(salon, owner_membership):
    first = activate_owner_profile(salon=salon, user=owner_membership.user)
    second = activate_owner_profile(salon=salon, user=owner_membership.user)
    assert first.pk == second.pk
    owner_membership.refresh_from_db()
    assert owner_membership.role == SalonMembership.Role.OWNER
    assert StaffProfile.scoped(salon).filter(membership=owner_membership).count() == 1


@pytest.mark.django_db
def test_activation_rejects_non_owner(salon):
    user = User.objects.create_user(phone="+989121239875")
    SalonMembership.objects.create(salon=salon, user=user, role="manager")
    with pytest.raises(PermissionDenied):
        activate_owner_profile(salon=salon, user=user)


@pytest.mark.django_db
def test_owner_activation_endpoint(client, salon, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    url = reverse("staff:activate_owner")
    assert client.get(url).status_code == 405
    response = client.post(url)
    profile = StaffProfile.scoped(salon).get(membership=owner_membership)
    assert response.status_code == 302
    assert response.url == reverse("staff:detail", kwargs={"pk":profile.pk}) + "?edit=1"
