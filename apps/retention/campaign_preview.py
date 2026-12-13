"""Conservative SMS size estimates; provider billing remains authoritative."""
from django.conf import settings


def sms_parts(text):
    # Persian and other non-GSM messages use UTF-16 units. Treat all text as
    # Unicode conservatively, including Latin-only texts and emoji.
    units = len(text.encode("utf-16-le")) // 2
    return 0 if not units else 1 if units <= 70 else (units + 66) // 67


def estimate_snapshot(recipients):
    total = sum(sms_parts(text) for text in recipients)
    rate = getattr(settings, "BEAUTYOS_SMS_ESTIMATE_TOMAN_PER_PART", None)
    # No invented vendor tariff, no charge or wallet mutation.
    rate = rate if isinstance(rate, int) and not isinstance(rate, bool) and rate > 0 else None
    return {"parts": total, "rate": rate, "cost": total * rate if rate is not None else None}
