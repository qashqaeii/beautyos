"""Solo growth review; reuse existing follow-up records, never enqueue messages."""
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q, Count
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.retention.models import FollowUp, AutomationMessage
from apps.salons.entitlements import entitlements_for
from apps.salons.models import SalonMembership


def growth_review(*, salon, membership, limit=25):
    """Review existing open follow-ups; no implicit sync or messaging side effects."""
    if (not membership or membership.salon_id != salon.pk or not membership.is_active
            or membership.role != SalonMembership.Role.OWNER
            or not salon.is_active or not entitlements_for(salon).is_solo):
        raise PermissionDenied
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    now = timezone.now()
    upcoming = Appointment.scoped(salon).filter(
        customer_id=OuterRef("customer_id"), start_at__gte=now,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    )
    messages = AutomationMessage.scoped(salon).filter(
        followup_id=OuterRef("pk"), customer_id=OuterRef("customer_id"),
        kind="winback", status__in=["pending","claimed","accepted","delivered","unknown"],
    )
    queue = FollowUp.scoped(salon).filter(
        customer__salon=salon, customer__is_deleted=False,
        status=FollowUp.Status.OPEN,
    ).exclude(cycle_key="").annotate(
        has_booking=Exists(upcoming), has_message=Exists(messages),
    )
    eligible = queue.filter(has_booking=False, has_message=False,
        customer__marketing_consent=True).exclude(customer__phone="")
    counts = queue.aggregate(
        open_count=Count("pk"),
        booked_count=Count("pk",filter=Q(has_booking=True)),
        contacted_or_pending_count=Count("pk",filter=Q(has_message=True)),
    )
    rows = eligible.order_by("-days_since_visit","pk").values(
        "pk","customer_id","customer__full_name","days_since_visit","priority","reason",
    )[:limit]
    return {**counts,"eligible_count":eligible.count(),"candidates":list(rows),
            "basis":"existing_followup_cycles","as_of":timezone.localdate(now)}
