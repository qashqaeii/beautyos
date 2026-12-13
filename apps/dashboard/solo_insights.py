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


def financial_insights(*, salon, first, last):
    """Reuse the financial dashboard projection for equal-length local date ranges.

    The operating estimate is not a cash balance or audited net profit.
    Receivables are current balances, not historical snapshots.
    """
    from datetime import date, datetime
    from apps.dashboard.role_services import day_bounds
    from apps.finance.dashboard import finance_dashboard

    if any(not isinstance(day, date) or isinstance(day, datetime) for day in (first, last)):
        raise ValueError("Local calendar dates required")
    days = (last - first).days + 1
    if not 1 <= days <= 366 or last > timezone.localdate():
        raise ValueError("Use a past or current interval of at most 366 days")

    def project(a, b):
        start, _ = day_bounds(a)
        _, end = day_bounds(b)
        return finance_dashboard(salon, {
            "start_dt": start, "end_dt": end,
            "start_date": a, "end_date": b,
        })

    previous_first = first - timedelta(days=days)
    previous_last = first - timedelta(days=1)
    current = project(first, last)
    previous = project(previous_first, previous_last)
    fields = (
        "received", "refunded", "net_received", "earned", "total_earned",
        "general_expenses", "material_total", "specialist_cost", "product_cost",
        "inventory_purchases", "guest_fixed", "guest_rent", "operating_estimate",
    )
    metrics = {key: {"current": current[key], "previous": previous[key],
                     "difference": current[key] - previous[key]}
               for key in fields}
    for metric in metrics.values():
        baseline = metric["previous"]
        metric["change_percent"] = (
            round(metric["difference"] * 100 / baseline, 1) if baseline > 0 else None
        )
    return {
        "first": first, "last": last,
        "previous_first": previous_first, "previous_last": previous_last,
        "metrics": metrics,
        "service_contribution": current["service_rows"],
        "current_receivables": current["receivable_total"],
        "current_staff_due": current["staff_due_total"],
        "chart": current["chart"],
        "includes_partial_today": last == timezone.localdate(),
    }
