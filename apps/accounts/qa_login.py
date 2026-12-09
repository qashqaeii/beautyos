"""Non-routable numeric login aliases for owner-seeded QA staff.

Never enable this path in production or on an externally accessible server.
"""
import os
import re

from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.db import connection

from apps.accounts.models import User

ALIAS = re.compile(r"0900000(80(?:0[0-9]|1[0-2]))")
MARK = "qa-owner-salon-v1"


def enabled():
    return (
        settings.DEBUG
        and getattr(settings, "ALLOW_DEMO_SEED", False)
        and os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings.local"
        and os.environ.get("BEAUTYOS_QA_LOGIN") == "1"
        and connection.vendor == "sqlite"
        and settings.BEAUTYOS_SMS_PROVIDER == "apps.accounts.sms.DevSMSProvider"
        and not getattr(settings, "BEAUTYOS_AUTOMATION_SEND_ENABLED", False)
    )


def is_loopback(ip):
    return ip in ("127.0.0.1", "::1")


def _eligible_users():
    return User.objects.filter(
        is_active=False, is_staff=False, is_superuser=False,
        phone__startswith="QA",
        salon_memberships__is_active=True,
        salon_memberships__salon__is_active=True,
        salon_memberships__role__in=("specialist", "receptionist"),
        salon_memberships__staff_profile__bio=MARK,
        salon_memberships__staff_profile__is_active=True,
        salon_memberships__staff_profile__is_deleted=False,
    ).distinct()


def alias_user(phone, ip):
    match = ALIAS.fullmatch(str(phone))
    if not match or not enabled() or not is_loopback(ip):
        return None
    users = list(_eligible_users().filter(phone__endswith=match.group(1))[:2])
    if len(users) != 1:
        return None
    user = users[0]
    if user.has_usable_password() or user.salon_memberships.count() != 1:
        return None
    # Do not shadow a real registered account.
    if User.objects.filter(phone="+98"+phone[1:]).exists():
        return None
    return user


class QALocalBackend(ModelBackend):
    def authenticate(self, request, **kwargs):
        # Only the regular OTP verification view may create a QA session.
        return None

    def get_user(self, user_id):
        if not enabled():
            return None
        user = _eligible_users().filter(pk=user_id).first()
        if user and not user.has_usable_password() and user.salon_memberships.count() == 1:
            return user
        return None
