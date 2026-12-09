"""Fail-closed protection for synthetic staff accounts."""
import os
from django.conf import settings
from django.db import connection
from apps.accounts.models import User

MARK = "qa-owner-salon-v1"

def enabled():
    return (settings.DEBUG and getattr(settings, "ALLOW_DEMO_SEED", False)
        and os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings.local"
        and connection.vendor == "sqlite"
        and settings.BEAUTYOS_SMS_PROVIDER == "apps.accounts.sms.DevSMSProvider"
        and not getattr(settings, "BEAUTYOS_AUTOMATION_SEND_ENABLED", False))

def is_qa_phone(phone):
    return User.objects.filter(phone=phone, salon_memberships__staff_profile__bio=MARK).exists()

def login_allowed(phone, ip):
    return not is_qa_phone(phone) or (enabled() and ip in ("127.0.0.1", "::1"))

class QALoginGuardMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and not login_allowed(request.user.phone, request.META.get("REMOTE_ADDR")):
            from django.contrib.auth import logout
            from django.shortcuts import redirect
            logout(request)
            return redirect("accounts:login")
        return self.get_response(request)
