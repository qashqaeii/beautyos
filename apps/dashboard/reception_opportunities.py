"""Read-only receptionist opportunities; booking remains in the scheduling workflow."""
from datetime import timedelta

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import SchedulingError, staff_is_available, has_overlap
from apps.dashboard.role_services import day_bounds
from apps.retention.services import open_queue
from apps.waitlist.models import WaitlistEntry


def actionable_followups(salon, today, now):
    future = Appointment.scoped(salon).filter(
        customer_id=OuterRef("customer_id"), start_at__gte=now,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    )
    return open_queue(salon).filter(
        Q(next_follow_up_at__lte=today) | Q(next_follow_up_at__isnull=True)
    ).annotate(has_future=Exists(future)).filter(has_future=False)


def cancellation_opportunities(salon, today, now):
    _, end = day_bounds(today)
    cancelled = Appointment.scoped(salon).filter(
        status=Appointment.Status.CANCELLED, start_at__gte=now, start_at__lt=end,
        staff__salon=salon, service__salon=salon,
        staff__is_active=True, staff__is_bookable=True, staff__is_deleted=False,
        service__is_active=True, service__is_deleted=False,
    ).select_related("staff", "service").order_by("start_at", "pk")[:20]
    rows = []
    seen = set()
    for appt in cancelled:
        duration = appt.service.duration_minutes
        key = (appt.staff_id, appt.service_id, appt.start_at)
        if key in seen or duration <= 0:
            continue
        seen.add(key)
        slot_end = appt.start_at + timedelta(minutes=duration)
        if slot_end > appt.end_at or not appt.staff.services.filter(pk=appt.service_id).exists():
            continue
        try:
            staff_is_available(appt.staff, appt.start_at, slot_end)
        except SchedulingError:
            continue
        if has_overlap(salon, appt.staff_id, appt.start_at, slot_end):
            continue
        # Do not advertise a specialist with an already overdue active service.
        if Appointment.scoped(salon).filter(
            staff_id=appt.staff_id, status=Appointment.Status.CHECKED_IN,
            service_started_at__isnull=False, end_at__lte=now,
        ).exists():
            continue
        conflicting = Appointment.scoped(salon).filter(
            customer_id=OuterRef("customer_id"), start_at__lt=slot_end, end_at__gt=appt.start_at,
            status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
        )
        candidates = WaitlistEntry.scoped(salon).filter(
            status=WaitlistEntry.Status.OPEN, appointment__isnull=True,
            service_id=appt.service_id, customer__salon=salon, customer__is_deleted=False,
        ).filter(
            Q(preferred_staff__isnull=True) | Q(preferred_staff_id=appt.staff_id),
            Q(preferred_date__isnull=True) | Q(preferred_date=today),
            Q(preferred_time__isnull=True) | Q(preferred_time=timezone.localtime(appt.start_at).time()),
        ).annotate(conflicting=Exists(conflicting)).filter(conflicting=False).select_related("customer").order_by("-priority", "created_at", "pk")[:3]
        rows.append({"appointment": appt, "end": slot_end, "candidates": list(candidates)})
        if len(rows) == 5:
            break
    return rows


def complementary_services(salon, customer, limit=3):
    """Suggest services actually purchased together by other salon customers.
    This is a booking suggestion, not a clinical or cosmetic suitability assessment.
    """
    from django.db.models import Count
    from apps.services.models import Service
    history = Appointment.scoped(salon).filter(status=Appointment.Status.COMPLETED)
    own = history.filter(customer=customer)
    latest = own.order_by("-start_at", "-pk").first()
    if not latest:
        return []
    peers = history.filter(service_id=latest.service_id).exclude(customer=customer).values("customer_id")
    known = own.values("service_id")
    future = Appointment.scoped(salon).filter(customer=customer, start_at__gte=timezone.now(),
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN]).values("service_id")
    ranked = history.filter(customer_id__in=peers, customer__salon=salon, customer__is_deleted=False,
        service__salon=salon, service__is_active=True, service__is_deleted=False
    ).exclude(service_id__in=known).exclude(service_id__in=future).values("service_id").annotate(
        support=Count("customer_id", distinct=True)).filter(support__gte=3).order_by("-support","service_id")[:limit]
    ids = [row["service_id"] for row in ranked]
    services = Service.scoped(salon).filter(pk__in=ids, is_active=True, is_deleted=False).in_bulk()
    return [services[pk] for pk in ids if pk in services]


def service_revisit_due(salon, today, now, limit=8):
    """Latest completed visit per customer/service; no future booking for that service."""
    from apps.services.models import Service
    from django.db.models import Max
    from apps.core.utils.dates import to_jalali
    rows = []
    history = Appointment.scoped(salon).filter(status=Appointment.Status.COMPLETED,
        customer__salon=salon, customer__is_deleted=False, customer__marketing_consent=True,
        service__salon=salon, completed_at__isnull=False)
    future = Appointment.scoped(salon).filter(customer_id=OuterRef("customer_id"),
        service_id=OuterRef("service_id"), start_at__gte=now,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN])
    for service in Service.scoped(salon).filter(is_active=True,is_deleted=False,revisit_days__gte=1,revisit_days__lte=365):
        cutoff = day_bounds(today - timedelta(days=service.revisit_days))[1]
        candidates = history.filter(service=service).annotate(has_future=Exists(future)).filter(has_future=False).order_by().values("customer_id").annotate(last=Max("completed_at")).filter(last__lt=cutoff).order_by("last","customer_id")[:limit]
        for row in candidates:
            due = timezone.localdate(row["last"]) + timedelta(days=service.revisit_days)
            rows.append({"customer_id":row["customer_id"],"service":service,"due":due,"due_label":to_jalali(due),"overdue":(today-due).days})
    rows.sort(key=lambda row:(row["due"],row["customer_id"],row["service"].pk))
    rows = rows[:limit]
    from apps.customers.models import Customer
    customers = Customer.scoped(salon).filter(is_deleted=False,marketing_consent=True,pk__in=[row["customer_id"] for row in rows]).in_bulk()
    for row in rows:
        row["customer"] = customers.get(row["customer_id"])
    return [row for row in rows if row["customer"]]
