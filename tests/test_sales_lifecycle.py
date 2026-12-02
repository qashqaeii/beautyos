import pytest
from apps.platform_admin.models import SalesLead, SalesActivity
from apps.platform_admin.sales_lifecycle import capture_registration


@pytest.mark.django_db
def test_registration_capture_is_idempotent(salon, owner_membership):
    user = owner_membership.user
    first = capture_registration(salon=salon, user=user)
    second = capture_registration(salon=salon, user=user)
    assert first.pk == second.pk
    assert first.phone == user.phone
    assert first.owner_id is None
    assert SalesLead.objects.filter(salon=salon).count() == 1
    assert SalesActivity.objects.filter(lead=first).count() == 1
