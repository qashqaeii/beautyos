"""Read-only appointment performance projection; booked prices are not cash or profit."""
from datetime import timedelta

from django.db.models import Count, Sum, Q
from django.db.models.functions import ExtractHour
from django.utils import timezone

from apps.appointments.models import Appointment


def appointment_insights(*, salon, start, end):
    """Aggregate a bounded, timezone-aware half-open interval for one salon."""
    if timezone.is_naive(start) or timezone.is_naive(end):
        raise ValueError("Timezone-aware bounds required")
    if not timedelta(0) < end - start <= timedelta(days=366):
        raise ValueError("Interval must be positive and at most 366 days")
    qs = Appointment.scoped(salon).filter(
        start_at__gte=start, start_at__lt=end,
        customer__salon=salon, staff__salon=salon, service__salon=salon,
    ).order_by()
    completed = qs.filter(status=Appointment.Status.COMPLETED)
    totals = qs.aggregate(
        scheduled=Count("pk"),
        completed=Count("pk", filter=Q(status=Appointment.Status.COMPLETED)),
        cancelled=Count("pk", filter=Q(status=Appointment.Status.CANCELLED)),
        no_show=Count("pk", filter=Q(status=Appointment.Status.NO_SHOW)),
        completed_booked_value=Sum("price_toman", filter=Q(status=Appointment.Status.COMPLETED)),
    )
    totals["completed_booked_value"] = int(totals["completed_booked_value"] or 0)
    services = list(completed.values("service_id", "service__name").annotate(
        visits=Count("pk"), booked_value=Sum("price_toman"),
    ).order_by("-booked_value", "service_id"))
    hours = list(completed.annotate(hour=ExtractHour("start_at", tzinfo=timezone.get_current_timezone()))
        .values("hour").annotate(visits=Count("pk"), booked_value=Sum("price_toman")).order_by("hour"))
    return {"totals": totals, "services": services, "hours": hours}
