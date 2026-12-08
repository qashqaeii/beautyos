import pytest
from django.urls import reverse
from apps.platform_admin.models import OperationsRecord
from apps.audit.models import AuditLog


@pytest.mark.django_db
def test_record_and_close(client,admin_user):
    client.force_login(admin_user)
    url=reverse("platform_admin:operations_registry")
    assert client.post(url,{"kind":"backup","title":"test","severity":"normal","evidence":"reference"}).status_code==302
    row=OperationsRecord.objects.get()
    endpoint=reverse("platform_admin:operations_record_close",args=[row.pk])
    invalid = client.post(endpoint,{"resolution":""})
    assert invalid.status_code == 400
    assert invalid.context["resolution_form"].errors
    row.refresh_from_db()
    assert row.status == "open"
    assert AuditLog.objects.filter(entity_type="operations_record").count() == 1
    assert client.post(endpoint,{"resolution":"reviewed"}).status_code==302
    row.refresh_from_db()
    assert row.closed_by==admin_user and row.status=="closed"
    assert AuditLog.objects.filter(entity_type="operations_record").count()==2


@pytest.mark.django_db
@pytest.mark.parametrize("route",["operations_registry","operations_access"])
def test_access(client,admin_user,owner_membership,route):
    url=reverse("platform_admin:"+route)
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200
