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


def customer_insights(*, salon, as_of=None, limit=25):
    """Current follow-up candidates, using distinct completed visit days.

    Thresholds are heuristics, not predicted churn probabilities. A future
    booking suppresses a follow-up suggestion, not the historical segment.
    """
    from datetime import date, datetime
    from math import ceil
    from statistics import median
    from collections import Counter
    from django.db.models.functions import TruncDate
    from apps.customers.models import Customer
    from apps.dashboard.role_services import day_bounds

    today = timezone.localdate()
    as_of = today if as_of is None else as_of
    if not isinstance(as_of, date) or isinstance(as_of, datetime) or as_of != today:
        raise ValueError("Customer insights describe the current local date only")
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    tz = timezone.get_current_timezone()
    _, end = day_bounds(as_of)
    now = timezone.now()
    customers = Customer.scoped(salon).filter(is_deleted=False).order_by("pk")
    appointments = Appointment.scoped(salon).filter(
        customer__salon=salon, customer__is_deleted=False,
        staff__salon=salon, service__salon=salon,
    ).order_by()
    # One year is a bounded observation window, not lifetime visit history.
    first = as_of - timedelta(days=365)
    start, _ = day_bounds(first)
    days = appointments.filter(
        status=Appointment.Status.COMPLETED, start_at__gte=start,
        start_at__lt=end, start_at__lte=now,
    ).annotate(day=TruncDate("start_at", tzinfo=tz)).values_list("customer_id", "day").distinct().order_by("customer_id", "day")
    history = {}
    for customer_id, day in days.iterator(chunk_size=2000):
        history.setdefault(customer_id, []).append(day)
    upcoming = set(appointments.filter(
        start_at__gte=now, status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    ).values_list("customer_id", flat=True).distinct())
    counts = Counter({key: 0 for key in ("no_recent_history", "one_visit", "returning", "loyal", "overdue", "long_overdue")})
    candidates = []
    loyal = []
    intervals = []
    visited = 0
    repeat = 0
    for customer in customers.values("pk", "full_name", "marketing_consent").iterator(chunk_size=1000):
        visits = history.get(customer["pk"], [])
        n = len(visits)
        if not n:
            counts["no_recent_history"] += 1
            continue
        visited += 1
        repeat += n >= 2
        elapsed = (as_of - visits[-1]).days
        gaps = [(b - a).days for a, b in zip(visits, visits[1:])]
        intervals.extend(gaps)
        cadence = max(7, ceil(median(gaps))) if len(gaps) >= 2 else None
        # Require three distinct visit days before personalizing the interval.
        due = max(14, cadence) if cadence is not None else 60
        if elapsed >= max(90, due * 3):
            segment = "long_overdue"
        elif elapsed >= max(30, ceil(due * 1.5)):
            segment = "overdue"
        elif n >= 3:
            segment = "loyal"
        elif n == 2:
            segment = "returning"
        else:
            segment = "one_visit"
        counts[segment] += 1
        row = {
            "customer_id": customer["pk"], "name": customer["full_name"],
            "visit_days": n, "last_visit": visits[-1], "days_since_visit": elapsed,
            "cadence_days": cadence, "segment": segment,
            "next_suggested_day": visits[-1] + timedelta(days=due),
            "has_upcoming_booking": customer["pk"] in upcoming,
            "marketing_consent": customer["marketing_consent"],
        }
        if segment == "loyal":
            loyal.append(row)
        if segment in ("overdue", "long_overdue") and not row["has_upcoming_booking"]:
            candidates.append(row)
    candidates.sort(key=lambda row: (row["segment"] != "long_overdue", -row["days_since_visit"], row["customer_id"]))
    loyal.sort(key=lambda row: (-row["visit_days"], row["days_since_visit"], row["customer_id"]))
    return {
        "as_of": as_of, "observation_start": first,
        "segments": dict(counts), "visited_customers": visited,
        "repeat_customers": repeat,
        "repeat_rate": round(100 * repeat / visited, 1) if visited else None,
        "median_visit_gap_days": median(intervals) if intervals else None,
        "follow_up_count": len(candidates), "follow_up_candidates": candidates[:limit],
        "loyal_customers": loyal[:limit],
    }
