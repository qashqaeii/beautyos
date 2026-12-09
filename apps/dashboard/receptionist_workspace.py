"""Operational, read-only receptionist dashboard; all mutations remain in existing workflows."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.core.utils.dates import today_jalali_label
from apps.dashboard.role_services import day_bounds
from apps.retention.models import FollowUp
from apps.salons.models import SalonMembership
from apps.salons.permissions_policy import (
    P_APPOINTMENT_VIEW, P_APPOINTMENT_CREATE, P_CUSTOMER_VIEW,
    P_CUSTOMER_CREATE, P_PAYMENT_CREATE, P_PAYMENT_VIEW,
    P_WAITLIST_MANAGE, has_permission,
)


def render_receptionist_workspace(request):
    membership = request.membership
    if (not membership or membership.role != SalonMembership.Role.RECEPTIONIST
            or not has_permission(membership, P_APPOINTMENT_VIEW)):
        raise PermissionDenied
    today = timezone.localdate()
    now = timezone.now()
    start, end = day_bounds(today)
    _, tomorrow_end = day_bounds(today + timedelta(days=1))
    scoped = Appointment.scoped(request.salon)
    day = scoped.filter(start_at__gte=start, start_at__lt=end).exclude(
        status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW])
    status = Appointment.Status
    stats = day.aggregate(
        total=Count("pk"),
        pending=Count("pk", filter=Q(status=status.PENDING)),
        waiting=Count("pk", filter=Q(status=status.CHECKED_IN, service_started_at__isnull=True)),
        serving=Count("pk", filter=Q(status=status.CHECKED_IN, service_started_at__isnull=False)),
        completed=Count("pk", filter=Q(status=status.COMPLETED)),
    )
    can_customers = has_permission(membership, P_CUSTOMER_VIEW)
    followups = FollowUp.scoped(request.salon).none()
    if can_customers:
        followups = FollowUp.scoped(request.salon).filter(
            status=FollowUp.Status.OPEN, customer__salon=request.salon,
        ).filter(Q(next_follow_up_at__lte=today) | Q(next_follow_up_at__isnull=True))
    followup_count = followups.count()
    desk = reverse("reception:desk")
    retention = reverse("retention:queue")

    def item(label, icon, url, value=None):
        return dict(label=label, icon=icon, url=url, value=value)

    metrics = [
        item("نوبت‌های فعال امروز", "calendar-days", desk, stats["total"]),
        item("در انتظار تأیید", "hourglass", desk, stats["pending"]),
        item("منتظر شروع خدمت", "users", desk, stats["waiting"]),
        item("در حال دریافت خدمت", "scissors", desk, stats["serving"]),
        item("خدمات تکمیل‌شده", "circle-check", desk, stats["completed"]),
    ]
    if can_customers:
        metrics.append(item("پیگیری سررسیدشده", "phone-call", retention, followup_count))
    actions = [item("میز پذیرش", "clipboard-check", desk),
               item("تقویم نوبت‌ها", "calendar-days", reverse("appointments:calendar")),
               item("متخصصان", "users-round", reverse("dashboard:specialists"))]
    can_book = has_permission(membership, P_APPOINTMENT_CREATE)
    if can_customers:
        actions.append(item("جستجوی مشتری", "search", reverse("customers:list")))
        actions.append(item("پیگیری مشتریان", "phone-call", retention))
    if has_permission(membership, P_CUSTOMER_CREATE):
        actions.append(item("مشتری جدید", "user-plus", reverse("customers:create")))
    if has_permission(membership, P_PAYMENT_CREATE) and has_permission(membership, P_PAYMENT_VIEW):
        actions.append(item("صندوق و تسویه", "wallet", reverse("finance:checkout_customers")))
    if has_permission(membership, P_WAITLIST_MANAGE):
        actions.append(item("لیست انتظار", "list-ordered", reverse("waitlist:queue")))
    alerts = [
        item("تأیید نوبت‌های پیش رو تا پایان فردا", "calendar-clock", desk,
             scoped.filter(status=status.PENDING, start_at__gte=now, start_at__lt=tomorrow_end).count()),
        item("مشتریان با بیش از ۱۰ دقیقه تأخیر", "clock", desk,
             day.filter(status=status.CONFIRMED, start_at__lt=now-timedelta(minutes=10)).count()),
        item("مشتریان منتظر شروع خدمت", "users", desk, stats["waiting"]),
    ]
    if can_customers:
        alerts.append(item("پیگیری مشتریان", "phone-call", retention, followup_count))
    if has_permission(membership, P_WAITLIST_MANAGE):
        alerts.append(item("نوبت‌های لغوشده آینده امروز؛ بررسی لیست انتظار", "calendar-x",
                           reverse("waitlist:queue"),
                           scoped.filter(status=status.CANCELLED, start_at__gte=now, start_at__lt=end).count()))
    upcoming = day.filter(start_at__gte=now, status__in=[status.PENDING, status.CONFIRMED]).select_related(
        "customer", "service", "staff").order_by("start_at", "pk")[:6]
    return render(request, "dashboard/receptionist_workspace.html", {
        "today_jalali": today_jalali_label(), "stats": stats, "metrics": metrics,
        "actions": actions, "alerts": [a for a in alerts if a["value"]],
        "upcoming": upcoming, "can_book": can_book, "can_customers": can_customers,
        "followup_count": followup_count,
        "followups": followups.select_related("customer").order_by("next_follow_up_at", "pk")[:5],
    })
