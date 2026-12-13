"""Read-only marketing metrics. Association is not causal attribution."""
from datetime import timedelta
from django.db.models import Count, Exists, OuterRef, Q, Subquery, F, Sum
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.retention.models import AutomationMessage, Campaign
from apps.loyalty.models import LoyaltyVoucher, LoyaltyAccount
from apps.loyalty.solo_referrals import referral_summary


def percent(numerator, denominator):
    return round(100 * numerator / denominator, 1) if denominator else None


def marketing_analytics(salon, *, days=30, now=None, include_loyalty=False):
    if days not in (30, 60, 90):
        days = 30
    now = now or timezone.now()
    start = now - timedelta(days=days)
    visits = Appointment.scoped(salon).filter(status=Appointment.Status.COMPLETED,
        customer__salon=salon, customer__is_deleted=False, start_at__lt=now)
    period = visits.filter(start_at__gte=start)
    prior = visits.filter(customer_id=OuterRef("customer_id"), start_at__lt=start)
    returning = period.annotate(has_prior=Exists(prior)).filter(has_prior=True)
    visited = period.values("customer_id").distinct().count()
    repeated = returning.values("customer_id").distinct().count()
    sms = AutomationMessage.scoped(salon).filter(kind="campaign",
        customer__salon=salon, campaign_recipient__salon=salon,
        campaign_recipient__campaign__salon=salon, campaign_recipient__customer_id=F("customer_id"),
        attempted_at__gte=start, attempted_at__lt=now)
    delivery = sms.aggregate(
        attempted=Count("pk"),
        delivered=Count("pk", filter=Q(status="delivered")),
        accepted=Count("pk", filter=Q(status="accepted")),
        failed=Count("pk", filter=Q(status="failed")),
        unknown=Count("pk", filter=Q(status="unknown")),
    )
    # Attempt time is not a delivery timestamp. Restrict to delivered messages
    # with a full 14-day observation window, and count unique customers.
    mature = sms.filter(status="delivered", attempted_at__lte=now-timedelta(days=14))
    first = mature.filter(customer_id=OuterRef("customer_id")).order_by("attempted_at","pk")
    cohort = mature.filter(pk=Subquery(first.values("pk")[:1]))
    later = visits.filter(customer_id=OuterRef("customer_id"),
        start_at__gt=OuterRef("attempted_at"),
        start_at__lte=OuterRef("attempted_at")+timedelta(days=14))
    observed = cohort.annotate(has_visit=Exists(later))
    audience = observed.count()
    returned = observed.filter(has_visit=True).count()
    result = {
        "days": days, "visited": visited, "returning": repeated,
        "return_rate": percent(repeated,visited),
        "new": visited-repeated, "delivery": delivery,
        "delivery_rate": percent(delivery["delivered"],delivery["attempted"]),
        "observed": audience, "post_campaign_visits": returned,
        "post_campaign_rate": percent(returned,audience),
        "campaign_count": Campaign.scoped(salon).filter(scheduled_at__gte=start,scheduled_at__lt=now).count(),
    }
    result["visit_chart"] = [
        {"label": "مشتریان بازگشتی", "count": repeated, "share": percent(repeated, visited) or 0, "tone": "rose"},
        {"label": "اولین مراجعه", "count": visited-repeated, "share": percent(visited-repeated, visited) or 0, "tone": "sand"},
    ]
    result["delivery_chart"] = [
        {"label": label, "count": delivery[key], "share": percent(delivery[key],delivery["attempted"]) or 0, "tone": tone}
        for key,label,tone in (("delivered","تحویل تأییدشده","sage"),("accepted","پذیرفته‌شده","sand"),("failed","ناموفق","rose"),("unknown","نامشخص","neutral"))
    ]
    if include_loyalty:
        vouchers = LoyaltyVoucher.scoped(salon).filter(customer__salon=salon,
            created_at__gte=start,created_at__lt=now)
        issued = vouchers.count()
        used = vouchers.filter(invoice__isnull=False,invoice__salon=salon).count()
        refs = referral_summary(salon)
        result["loyalty"] = {
            "issued": issued, "used": used, "voucher_rate": percent(used,issued),
            "referrals": refs, "referral_rate": percent(refs["awarded"],refs["total"]),
            "members": LoyaltyAccount.scoped(salon).filter(customer__salon=salon,customer__is_deleted=False).count(),
        }
    return result
