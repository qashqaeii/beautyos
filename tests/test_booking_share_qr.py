from io import BytesIO
import pytest
from django.urls import reverse
from PIL import Image


@pytest.mark.django_db
def test_booking_qr_is_tenant_scoped_and_print_ready(client, salon, owner_membership, monkeypatch):
    import qrcode
    original = qrcode.QRCode.add_data
    urls = []
    def capture(self, data, *args, **kwargs):
        urls.append(data)
        return original(self, data, *args, **kwargs)
    monkeypatch.setattr(qrcode.QRCode, "add_data", capture)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    endpoint = reverse("salons_settings:booking_qr")
    response = client.get(endpoint, {"download": "1"})
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response["Content-Disposition"].startswith("attachment;")
    assert urls == ["http://testserver" + reverse("salons_public:booking_start", kwargs={"slug":salon.slug})]
    image = Image.open(BytesIO(response.content))
    assert image.width == image.height
    assert image.width >= 400
    client.logout()
    assert client.get(endpoint).status_code in (302,403)
