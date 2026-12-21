"""Public auth pages use shared public_auth layout and design tokens."""

import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_login_page_uses_public_auth_shell(client):
    html = client.get(reverse("accounts:login")).content.decode()
    assert "public-auth-shell" in html
    assert "public-auth-steps" in html
    assert "public-auth--login" in html
    assert "register-progress__caption" not in html
    assert "register-submit" in html
    assert "register-step-number" in html
    assert html.count('aria-current="step"') == 1
    assert "public-auth-card" in html
    assert "btn-primary" in html
    assert "input-field" in html
    assert "luna-auth-phone-input" in html
    assert html.count('class="luna-auth-benefit-label"') == 4
    assert "مدیریت هوشمند" in html
    assert "سالن زیبایی شما" in html
    assert html.index('class="public-auth-card premium-card"') < html.index('class="public-auth-card__head"')
    assert 'data-theme="luna_signature"' in html


@pytest.mark.django_db
def test_register_page_uses_public_auth_shell(client):
    html = client.get(reverse("accounts:register")).content.decode()
    assert "public-auth-shell" in html
    assert "سالن زیبایی‌ات را ثبت کن" in html
    assert "public-auth--register" in html
    assert "register-progress__caption" not in html
    assert "aria-label=\"مراحل ثبت‌نام\"" in html
    assert "register-submit" in html
    assert "شماره موبایل مالک سالن" in html
    assert "ورود به پنل" in html
    assert "input-field--tel" in html
    assert "luna-auth-phone-input" in html
    assert "css/luna-auth.css" in html
    assert "images/photos/beautyos-register-hero.webp" in html
    assert "luna-auth-showcase" in html
    assert html.count('aria-current="step"') == 1
    assert 'name="csrfmiddlewaretoken"' in html
    assert 'name="phone"' in html


@pytest.mark.django_db
def test_verify_page_login_steps(client, settings):
    settings.DEBUG = True
    phone = "09121112233"
    from apps.accounts.models import User
    User.objects.create_user(phone="+989121112233")
    client.post(reverse("accounts:login"), {"step": "phone", "phone": phone})
    html = client.get(reverse("accounts:verify")).content.decode()
    assert "public-auth-shell" in html
    assert "کد ورود" in html
    assert "شماره موبایل" in html
    assert "public-auth--verify" in html
    assert "auth-steps--two" in html
    assert "auth-otp-form" in html
    assert "otp-resend-btn" in html
    assert "register-submit" in html
    assert "register-progress__caption" not in html


@pytest.mark.django_db
def test_verify_page_register_steps(client, settings):
    settings.DEBUG = True
    phone = "09129998844"
    client.post(reverse("accounts:register"), {"phone": phone})
    html = client.get(reverse("accounts:verify")).content.decode()
    assert "اطلاعات مالک" in html
    assert "تکمیل ثبت‌نام" in html
    assert "public-auth--verify" in html
    assert "auth-steps--two" not in html
    assert html.count('class="register-step-number"') == 4


@pytest.mark.django_db
def test_register_profile_page_shell(client, settings, monkeypatch):
    from apps.accounts.services import otp as otp_service
    from apps.accounts.sms import DevSMSProvider

    captured = {}

    class Cap(DevSMSProvider):
        def send_otp(self, phone, code, purpose):
            captured["code"] = code

    monkeypatch.setattr(otp_service, "get_sms_provider", lambda: Cap())
    settings.DEBUG = True
    phone = "09128887766"
    client.post(reverse("accounts:register"), {"phone": phone})
    verified = client.post(reverse("accounts:verify"), {"code": captured["code"]})
    assert verified.status_code == 302
    assert verified.url == reverse("accounts:register_workspace")
    workspace_page = client.get(verified.url)
    assert workspace_page.status_code == 200
    assert "سالن زیبایی شخصی" in workspace_page.content.decode()
    assert "سالن زیبایی تیمی" in workspace_page.content.decode()
    choice = client.post(reverse("accounts:register_workspace"), {"workspace_tier": "solo"})
    assert choice.status_code == 302
    assert choice.url == reverse("accounts:register_profile")
    response = client.get(choice.url)
    html = response.content.decode()
    assert response.status_code == 200
    assert "public-auth-shell" in html
    assert "اطلاعات شما" in html
    assert 'name="full_name"' in html
    assert html.count('class="register-step-number"') == 4
    assert "public-auth--profile" in html
    assert "register-progress__caption" not in html
    assert "register-submit" in html
    assert html.count('aria-current="step"') == 1

def test_auth_editorial_assets_exist():
    from django.contrib.staticfiles import finders

    assert finders.find("css/luna-auth.css")
    assert finders.find("css/phase7-ui-polish.css")
    assert finders.find("images/photos/beautyos-register-hero.webp")
