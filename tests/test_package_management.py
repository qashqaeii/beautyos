import pytest
from django.urls import reverse

from apps.packages.models import ServicePackage


@pytest.fixture
def packages(client, owner_membership, salon, salon_b):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    own = ServicePackage.objects.create(salon=salon, name="پکیج یک", price_toman=1000, session_count=2)
    other = ServicePackage.objects.create(salon=salon_b, name="پکیج دیگر", price_toman=2000, session_count=3)
    return own, other


@pytest.mark.django_db
def test_manage_package(client, packages):
    own, _ = packages
    detail = reverse("packages:detail", args=[own.pk])
    edit = reverse("packages:edit", args=[own.pk])
    status = reverse("packages:set_active", args=[own.pk])
    page = client.get(reverse("packages:list"))
    assert page.status_code == 200
    assert detail in page.content.decode()
    assert edit in page.content.decode()
    assert status in page.content.decode()
    assert client.get(detail).status_code == 200
    assert client.get(edit).context["form"].instance.pk == own.pk
    assert client.post(edit, {"name": "ویرایش", "price_toman": "2500", "session_count": 4,
                              "validity_days": 60, "is_active": "on"}).status_code == 302
    own.refresh_from_db()
    assert (own.name, own.price_toman, own.session_count) == ("ویرایش", 2500, 4)
    sale_url = reverse("packages:sell")
    assert client.get(sale_url, {"package": own.pk}).context["form"].initial["package"] == own.pk
    assert client.get(status).status_code == 405
    assert client.post(status, {"is_active": "invalid"}).status_code == 400
    for _ in range(2):
        assert client.post(status, {"is_active": "0"}).status_code == 302
    own.refresh_from_db()
    assert not own.is_active
    assert client.get(sale_url, {"package": own.pk}).status_code == 404
    assert client.post(status, {"is_active": "1"}).status_code == 302
    own.refresh_from_db()
    assert own.is_active


@pytest.mark.django_db
def test_package_management_is_tenant_scoped(client, packages):
    _, other = packages
    assert client.get(reverse("packages:detail", args=[other.pk])).status_code == 404
    assert client.get(reverse("packages:edit", args=[other.pk])).status_code == 404
    assert client.post(reverse("packages:edit", args=[other.pk]), {}).status_code == 404
    assert client.post(reverse("packages:set_active", args=[other.pk]), {"is_active": "0"}).status_code == 404
    assert client.get(reverse("packages:sell"), {"package": other.pk}).status_code == 404
    other.refresh_from_db()
    assert other.is_active


@pytest.mark.django_db
def test_receptionist_cannot_manage_packages(client, packages, salon):
    from apps.accounts.models import User
    from apps.salons.models import SalonMembership

    own, _ = packages
    receptionist = User.objects.create_user(phone="+989121222795")
    SalonMembership.objects.create(salon=salon, user=receptionist, role=SalonMembership.Role.RECEPTIONIST)
    client.force_login(receptionist)
    assert client.get(reverse("packages:detail", args=[own.pk])).status_code == 403
    assert client.get(reverse("packages:edit", args=[own.pk])).status_code == 403
    assert client.post(reverse("packages:set_active", args=[own.pk]), {"is_active": "0"}).status_code == 403
    own.refresh_from_db()
    assert own.is_active
