import pytest
from django.db import connection
from django.urls import reverse
from apps.accounts.models import User, OTPChallenge
from apps.accounts.qa_login import alias_user
from apps.salons.models import Salon, SalonMembership
from apps.staff.models import StaffProfile

pytestmark = [pytest.mark.django_db, pytest.mark.skipif(connection.vendor != "sqlite", reason="Local SQLite only")]


def test_qa_staff_alias_otp(client, settings, monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.local")
    monkeypatch.setenv("BEAUTYOS_QA_LOGIN", "1")
    settings.DEBUG = True
    settings.ALLOW_DEMO_SEED = True
    settings.BEAUTYOS_AUTOMATION_SEND_ENABLED = False
    settings.BEAUTYOS_SMS_PROVIDER = "apps.accounts.sms.DevSMSProvider"
    settings.AUTHENTICATION_BACKENDS = [
        "django.contrib.auth.backends.ModelBackend",
        "apps.accounts.qa_login.QALocalBackend",
    ]
    salon = Salon.objects.create(name="QA", business_type="beauty_women")
    user = User(phone="QA" + salon.pk.hex[:10] + "8010", full_name="QA receptionist", is_active=False)
    user.set_unusable_password()
    user.save()
    member = SalonMembership.objects.create(salon=salon, user=user, role="receptionist")
    StaffProfile.objects.create(salon=salon, membership=member, bio="qa-owner-salon-v1")
    phone = "09000008010"
    assert alias_user(phone, "127.0.0.1") == user
    assert alias_user(phone, "192.0.2.1") is None
    assert client.post(reverse("accounts:login"), {"phone": phone}, REMOTE_ADDR="127.0.0.1").status_code == 302
    code = client.session["dev_otp_code"]
    assert OTPChallenge.objects.filter(phone=phone).exists()
    response = client.post(reverse("accounts:verify"), {"code": code}, REMOTE_ADDR="127.0.0.1")
    assert response.status_code == 302
    assert client.session["_auth_user_id"] == str(user.pk)
    assert not User.objects.get(pk=user.pk).is_active
    monkeypatch.delenv("BEAUTYOS_QA_LOGIN")
    assert alias_user(phone, "127.0.0.1") is None
