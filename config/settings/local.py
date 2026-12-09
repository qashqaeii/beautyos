from .base import *  # noqa: F403

DEBUG = True
ALLOW_DEMO_SEED = True
ALLOW_SAMPLE_SEED = True
BEAUTYOS_DEMO_GRANT_PHONE = "09357930033"

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

INTERNAL_IPS = ["127.0.0.1"]


# Explicit opt-in, local-only QA sessions. Production never loads this backend.
if os.environ.get("BEAUTYOS_QA_LOGIN") == "1":
    AUTHENTICATION_BACKENDS = [
        "django.contrib.auth.backends.ModelBackend",
        "apps.accounts.qa_login.QALocalBackend",
    ]
