import pytest
from django.db import connection
from django.urls import reverse
from apps.accounts.models import User, OTPChallenge
from apps.accounts.qa_login import login_allowed
from apps.salons.models import Salon, SalonMembership
from apps.staff.models import StaffProfile

pytestmark = [pytest.mark.django_db, pytest.mark.skipif(connection.vendor != "sqlite", reason="Local SQLite only")]

def test_qa_staff_standard_otp(client, settings, monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.local")
    settings.DEBUG = True
    settings.ALLOW_DEMO_SEED = True
    settings.BEAUTYOS_AUTOMATION_SEND_ENABLED = False
    settings.BEAUTYOS_SMS_PROVIDER = "apps.accounts.sms.DevSMSProvider"
    salon = Salon.objects.create(name="QA", business_type="beauty_women")
    user = User.objects.create_user("09120008010", full_name="QA receptionist")
    member = SalonMembership.objects.create(salon=salon, user=user, role="receptionist")
    StaffProfile.objects.create(salon=salon, membership=member, bio="qa-owner-salon-v1")
    assert login_allowed(user.phone, "127.0.0.1")
    assert not login_allowed(user.phone, "192.0.2.1")
    assert client.post(reverse("accounts:login"), {"phone": "09120008010"}, REMOTE_ADDR="127.0.0.1").status_code == 302
    code = client.session["dev_otp_code"]
    assert OTPChallenge.objects.filter(phone=user.phone).exists()
    response = client.post(reverse("accounts:verify"), {"code": code}, REMOTE_ADDR="127.0.0.1")
    assert response.status_code == 302
    assert response.url == reverse("reception:desk")
    assert client.session["_auth_user_id"] == str(user.pk)
    assert client.session["active_salon_id"] == str(salon.pk)
    settings.DEBUG = False
    assert not login_allowed(user.phone, "127.0.0.1")
