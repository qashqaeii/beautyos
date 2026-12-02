import pytest
from django.urls import reverse
from apps.platform_admin.operations_center import health_snapshot


@pytest.mark.django_db
def test_database_probe():
    data=health_snapshot()
    assert data["checks"][0]["state"]=="ok"
    assert data["checked_at"]


@pytest.mark.django_db
@pytest.mark.parametrize("route",["operations_health","operations_team"])
def test_access(client,admin_user,owner_membership,route):
    url=reverse("platform_admin:"+route)
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200
