"""Explainable, read-only revisit recommendations, without external AI."""
from collections import defaultdict
from datetime import timedelta
from statistics import median

from django.db.models import F, Window
from django.db.models.functions import RowNumber
from django.utils import timezone

from apps.appointments.models import Appointment


def revisit_recommendations(salon, customers, *, now=None):
    """Return one recommendation per supplied active tenant customer.

    Bound history to six visits per customer/service and consider only
    the latest completed service, so unrelated services never determine cadence.
    """
    now = now or timezone.now()
    today = timezone.localdate(now)
    customers = {c.pk: c for c in customers if c.salon_id == salon.pk and not c.is_deleted}
    if not customers:
        return {}
    future_ids = set(Appointment.scoped(salon).filter(
        customer_id__in=customers, start_at__gte=now,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    ).values_list("customer_id", flat=True))
    eligible = set(customers) - future_ids
    if not eligible:
        return {}
    # Select latest completed visit before filtering inactive services:
    # do not recommend an unrelated older service instead.
    latest = Appointment.scoped(salon).filter(
        customer_id__in=eligible, status=Appointment.Status.COMPLETED, start_at__lte=now,
        service__salon=salon,
    ).annotate(rank=Window(expression=RowNumber(), partition_by=[F("customer_id")],
        order_by=[F("start_at").desc(), F("pk").desc()])).filter(rank=1).select_related("service")
    visits = {a.customer_id: a for a in latest if a.service.is_active and not a.service.is_deleted}
    if not visits:
        return {}
    from django.db.models import Q
    pairs = Q()
    for customer_id, a in visits.items():
        pairs |= Q(customer_id=customer_id, service_id=a.service_id)
    history = Appointment.scoped(salon).filter(pairs, status=Appointment.Status.COMPLETED,
        start_at__lte=now).annotate(rank=Window(expression=RowNumber(),
        partition_by=[F("customer_id"), F("service_id")], order_by=[F("start_at").desc(), F("pk").desc()])).filter(rank__lte=6)
    dates = defaultdict(set)
    for customer_id, start in history.values_list("customer_id", "start_at"):
        dates[customer_id].add(timezone.localtime(start).date())
    result = {}
    for customer_id, a in visits.items():
        service = a.service
        configured = service.revisit_days
        unique_days = sorted(dates[customer_id])
        intervals = [(b-a).days for a,b in zip(unique_days, unique_days[1:])]
        intervals = [days for days in intervals if 1 <= days <= 365]
        if configured and 1 <= configured <= 365:
            cadence, basis = configured, "service"
        elif len(intervals) >= 2:
            cadence, basis = int(median(intervals)+0.5), "history"
        else:
            # No invented schedule for a service with insufficient history.
            continue
        due = timezone.localtime(a.start_at).date() + timedelta(days=cadence)
        remaining = (due-today).days
        result[customer_id] = {
            "service": service.name, "cadence": cadence, "basis": basis,
            "due_date": due, "remaining": remaining, "overdue_days": max(0,-remaining),
            "status": "overdue" if remaining < 0 else "today" if remaining == 0 else "soon" if remaining <= 7 else "later",
            "marketing_consent": customers[customer_id].marketing_consent,
        }
    return result
