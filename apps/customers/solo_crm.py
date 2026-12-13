"""Read-only customer intelligence for the independent owner."""
from urllib.parse import urlencode

from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.dashboard.role_services import appointment_payment_summary
from apps.retention.models import FollowUp
from apps.salons.entitlements import entitlements_for
from apps.salons.models import SalonMembership
from apps.salons.permissions_policy import P_FINANCE_REPORTS, P_PAYMENT_CREATE, has_permission


def is_solo_owner(request):
    membership = request.membership
    return bool(membership and membership.is_active and membership.role == SalonMembership.Role.OWNER
                and entitlements_for(request.salon).is_solo)


def solo_customer_context(request, customer):
    if not is_solo_owner(request):
        return {}
    salon = request.salon
    appointments = Appointment.scoped(salon).filter(customer=customer)
    completed = appointments.filter(status=Appointment.Status.COMPLETED)
    latest = completed.select_related("service").order_by("-start_at", "-pk").first()
    followups = list(FollowUp.scoped(salon).filter(customer=customer,
        status__in=[FollowUp.Status.OPEN, FollowUp.Status.SNOOZED]).order_by("-created_at", "-pk")[:5])
    result = {
        "solo_crm": True,
        "solo_last_completed": latest,
        "solo_days_since_visit": max(0, (timezone.localdate() - timezone.localtime(latest.start_at).date()).days) if latest else None,
        "solo_followups": followups,
        "solo_followup_url": reverse("retention:queue") + "?" + urlencode({"q": customer.phone}),
        "solo_can_checkout": has_permission(request.membership, P_PAYMENT_CREATE),
    }
    from apps.salons.permissions_policy import P_LOYALTY_MANAGE
    if has_permission(request.membership, P_LOYALTY_MANAGE):
        from apps.loyalty.solo import customer_club_snapshot
        result["solo_club"] = customer_club_snapshot(salon, customer)
    from apps.salons.permissions_policy import P_LOYALTY_MANAGE
    if has_permission(request.membership, P_LOYALTY_MANAGE):
        from apps.loyalty.solo import solo_customer_loyalty
        result['solo_loyalty'] = solo_customer_loyalty(salon, customer)
    if has_permission(request.membership, P_FINANCE_REPORTS):
        owed = 0
        count = 0
        for appointment in completed.select_related("package_use").prefetch_related("payments").iterator(chunk_size=100):
            balance = appointment_payment_summary(appointment)["owed_toman"]
            owed += balance
            count += int(balance > 0)
        result.update(solo_balance=owed, solo_unpaid_count=count, solo_show_balance=True)
    return result
