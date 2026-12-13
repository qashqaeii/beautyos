"""Read-only marketing overview; customer segments use actual visits, not cached stats."""
from datetime import timedelta
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.retention.services import visit_customers, open_queue


def solo_marketing_summary(salon, *, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    settings = salon.settings
    low, medium, high = sorted(max(1, value) for value in (
        settings.retention_days_30, settings.retention_days_60, settings.retention_days_90))
    future = Appointment.scoped(salon).filter(
        customer_id=OuterRef("pk"), start_at__gte=now,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN])
    customers = visit_customers(salon).annotate(has_future=Exists(future))
    # Use local calendar days, consistent with the follow-up engine.
    due = today - timedelta(days=low)
    dormant = today - timedelta(days=high)
    rows = customers.aggregate(
        total=Count("pk"),
        booked=Count("pk", filter=Q(has_future=True)),
        due=Count("pk", filter=Q(has_future=False, actual_last_visit__date__lte=due, actual_last_visit__date__gt=dormant)),
        dormant=Count("pk", filter=Q(has_future=False, actual_last_visit__date__lte=dormant)),
        never_visited=Count("pk", filter=Q(has_future=False, actual_last_visit__isnull=True)),
    )
    rows["open_followups"] = open_queue(salon).count()
    rows["low_days"] = low
    rows["high_days"] = high
    return rows
