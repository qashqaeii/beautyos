import pytest
from django.urls import reverse

from apps.accounts.models import User


@pytest.mark.django_db
def test_login_phone_step_redirects_verify(client, settings, monkeypatch):
    settings.DEBUG = True
    phone = "+989121111111"
    User.objects.create_user(phone=phone)
    response = client.post(reverse("accounts:login"), {"step": "phone", "phone": "09121111111"})
    assert response.status_code == 302
    assert response.url == reverse("accounts:verify")
    verify = client.get(response.url)
    assert verify.status_code == 200
    assert "دریافت کد" not in verify.content.decode() or "کد ورود" in verify.content.decode()


@pytest.mark.django_db
def test_register_new_user_otp_to_profile(client, settings, monkeypatch):
    settings.DEBUG = True
    phone = "09122223333"
    client.post(reverse("accounts:register"), {"phone": phone})
    verify_get = client.get(reverse("accounts:verify"))
    dev = client.session.get("dev_otp_code")
    assert dev
    verified = client.post(reverse("accounts:verify"), {"code": dev})
    assert verified.status_code == 302
    assert verified.url == reverse("accounts:register_workspace")
    assert client.session.get("register_verification_id")
    # Registration must not skip the explicit personal/team salon choice.
    premature = client.post(reverse("accounts:register_profile"), {"full_name": "مالک تست"})
    assert premature.status_code == 302
    assert premature.url == reverse("accounts:register_workspace")
    assert not User.objects.filter(phone__contains="9122223333").exists()
    workspace = client.post(reverse("accounts:register_workspace"), {"workspace_tier": "salon"})
    assert workspace.status_code == 302
    assert workspace.url == reverse("accounts:register_profile")
    completed = client.post(reverse("accounts:register_profile"), {"full_name": "مالک تست"})
    assert completed.status_code == 302
    assert completed.url == reverse("dashboard:home")
    assert User.objects.filter(phone__contains="9122223333").exists()
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 200
    assert 'data-salon-onboarding' in response.content.decode()
    assert 'data-auto-open="true"' in response.content.decode()


@pytest.mark.django_db
def test_logout_get_does_not_end_session(client, owner_membership):
    client.force_login(owner_membership.user)
    client.get(reverse("accounts:logout"))
    assert client.get("/app/").status_code == 200
