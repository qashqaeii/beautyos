"""Tenant-scoped marketing segments derived from actual completed visits."""
from datetime import timedelta
from django.db.models import Count, Exists, OuterRef, Q, Subquery
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.retention.services import visit_customers, open_queue

SEGMENT_LABELS = {
    "booked": "دارای نوبت آینده",
    "due": "موعد پیگیری مراجعه",
    "dormant": "مشتریان غیرفعال",
    "never_visited": "بدون مراجعه ثبت‌شده",
}


def segment_base(salon, *, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    from apps.salons.models import SalonSettings
    settings = SalonSettings.objects.filter(salon=salon).first() or SalonSettings(salon=salon)
    low, medium, high = sorted(max(1, value) for value in (
        settings.retention_days_30, settings.retention_days_60, settings.retention_days_90))
    future = Appointment.scoped(salon).filter(
        customer_id=OuterRef("pk"), start_at__gte=now,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN])
    customers = visit_customers(salon).annotate(has_future=Exists(future))
    due = today - timedelta(days=low)
    dormant = today - timedelta(days=high)
    filters = {
        "booked": Q(has_future=True),
        "due": Q(has_future=False, actual_last_visit__date__lte=due, actual_last_visit__date__gt=dormant),
        "dormant": Q(has_future=False, actual_last_visit__date__lte=dormant),
        "never_visited": Q(has_future=False, actual_last_visit__isnull=True),
    }
    return customers, filters, low, high


def solo_marketing_summary(salon, *, now=None):
    customers, filters, low, high = segment_base(salon, now=now)
    rows = customers.aggregate(total=Count("pk"), **{
        name: Count("pk", filter=condition) for name, condition in filters.items()
    })
    rows["open_followups"] = open_queue(salon).count()
    rows["low_days"] = low
    rows["high_days"] = high
    return rows


def segment_customers(salon, segment, *, query="", consent="", now=None):
    customers, filters, _, _ = segment_base(salon, now=now)
    if segment not in filters:
        return customers.none()
    customers = customers.filter(filters[segment])
    if query:
        from apps.customers.search import picker_match
        match, _ = picker_match(query)
        customers = customers.filter(match)
    if consent == "yes":
        customers = customers.filter(marketing_consent=True)
    elif consent == "no":
        customers = customers.filter(marketing_consent=False)
    last = Appointment.scoped(salon).filter(customer_id=OuterRef("pk"), status=Appointment.Status.COMPLETED,
        service__salon=salon).order_by("-start_at", "-pk")
    return customers.annotate(last_service_name=Subquery(last.values("service__name")[:1])).order_by(
        "actual_last_visit", "pk")
