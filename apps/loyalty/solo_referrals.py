"""Read-only referral reporting using the existing referral ledger."""
from django.db.models import Count, Q, Exists, OuterRef
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.loyalty.models import Referral, LoyaltyPolicy


def referral_rows(salon):
    return Referral.scoped(salon).filter(referrer__salon=salon, referred__salon=salon)


def referral_summary(salon, customer=None):
    rows = referral_rows(salon)
    if customer is not None:
        if customer.salon_id != salon.pk or customer.is_deleted:
            return None
        rows = rows.filter(referrer=customer)
    counts = rows.aggregate(total=Count("pk"),
        pending=Count("pk", filter=Q(status="pending")),
        awarded=Count("pk", filter=Q(status="awarded")),
        reversed=Count("pk", filter=Q(status="reversed")))
    policy = LoyaltyPolicy.scoped(salon).first()
    counts["enabled"] = bool(policy and policy.enabled and policy.referral_points)
    counts["points"] = policy.referral_points if policy else 0
    if customer is not None:
        incoming = referral_rows(salon).filter(referred=customer).select_related("referrer").first()
        completed = Appointment.scoped(salon).filter(customer=customer,status=Appointment.Status.COMPLETED).exists()
        counts.update(incoming=incoming, can_register=counts["enabled"] and not incoming and not completed)
    return counts


def eligible_referrers(salon):
    completed = Appointment.scoped(salon).filter(customer_id=OuterRef("pk"),status=Appointment.Status.COMPLETED)
    return Customer.scoped(salon).filter(is_deleted=False).annotate(has_visit=Exists(completed)).filter(has_visit=True)
