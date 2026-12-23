"""Operational, read-only receptionist dashboard; all mutations remain in existing workflows."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import render
from apps.customers.models import Customer
from apps.dashboard.models import ReceptionLead, ReceptionHandover, ReceptionTask
from apps.dashboard.reception_assistant import recommendations, checklist_context
from apps.core.utils.phone import normalize_iran_mobile
from apps.loyalty.models import LoyaltyAccount
from apps.loyalty.tiers import tier_for_points
from apps.customers.queries import filter_customers
from apps.core.utils.dates import to_jalali
from apps.finance.cash_close import cash_totals
from apps.finance.models import CashClose
from apps.dashboard.role_services import appointment_payment_summary
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.core.utils.dates import today_jalali_label
from apps.dashboard.role_services import day_bounds
from apps.retention.models import FollowUp
from apps.dashboard.reception_opportunities import actionable_followups, cancellation_opportunities, complementary_services, service_revisit_due
from apps.staff.models import StaffProfile, StaffWorkHours, StaffTimeOff
from apps.staff.identity import specialist_profile_ids
from apps.staff.travel import salon_busy_intervals
from apps.salons.models import SalonWorkHours
from apps.salons.models import SalonMembership
from apps.salons.permissions_policy import (
    P_APPOINTMENT_VIEW, P_APPOINTMENT_CREATE, P_CUSTOMER_VIEW,
    P_CUSTOMER_CREATE, P_CUSTOMER_UPDATE, P_PAYMENT_CREATE, P_PAYMENT_VIEW,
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
        followups = actionable_followups(request.salon, today, now)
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
    operations_url = reverse("dashboard:reception_operations")
    actions.append(item("وظایف و تحویل شیفت", "clipboard-list", operations_url))
    my_tasks = ReceptionTask.scoped(request.salon).filter(assignee=request.user, completed_at__isnull=True)
    due_tasks = my_tasks.filter(ReceptionTask.due_filter(now))
    pending_tasks = due_tasks.count()
    inbox = ReceptionHandover.scoped(request.salon).filter(recipient=request.user, received_at__isnull=True)
    pending_handovers = inbox.count()
    waitlist_count = None
    if has_permission(membership, P_WAITLIST_MANAGE):
        from apps.waitlist.models import WaitlistEntry
        waitlist_count = WaitlistEntry.scoped(request.salon).filter(status=WaitlistEntry.Status.OPEN).count()
    can_book = has_permission(membership, P_APPOINTMENT_CREATE)
    if can_customers:
        actions.append(item("جستجوی مشتری", "search", reverse("customers:list")))
        actions.append(item("پیگیری مشتریان", "phone-call", retention))
    if has_permission(membership, P_CUSTOMER_CREATE):
        actions.append(item("مشتری جدید", "user-plus", reverse("dashboard:home") + "?create=1"))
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
    alerts.extend([item("وظایف سررسیدشده من", "clipboard-list", operations_url, pending_tasks), item("گزارش تحویل خوانده‌نشده", "inbox", operations_url, pending_handovers)])
    if can_customers:
        alerts.append(item("پیگیری مشتریان", "phone-call", retention, followup_count))
    if has_permission(membership, P_WAITLIST_MANAGE):
        alerts.append(item("نوبت‌های لغوشده آینده امروز؛ بررسی لیست انتظار", "calendar-x",
                           reverse("waitlist:queue"),
                           scoped.filter(status=status.CANCELLED, start_at__gte=now, start_at__lt=end).count()))
    can_leads = can_customers and has_permission(membership, P_CUSTOMER_CREATE) and has_permission(membership, P_CUSTOMER_UPDATE)
    due_leads = 0
    if can_leads:
        lead_url = reverse("dashboard:reception_leads")
        actions.append(item("درخواست‌های مشتریان", "inbox", lead_url))
        due_leads = ReceptionLead.scoped(request.salon).exclude(status__in=[ReceptionLead.Status.BOOKED, ReceptionLead.Status.CLOSED]).filter(follow_up_on__lte=today).count()
        alerts.append(item("پیگیری درخواست‌های سررسیدشده", "phone-call", lead_url, due_leads))
    rebook_rows = []
    if can_customers and can_book:
        from django.db.models import Exists, OuterRef
        future = scoped.filter(customer_id=OuterRef("customer_id"), start_at__gte=now,
            status__in=[status.PENDING, status.CONFIRMED, status.CHECKED_IN])
        recent = scoped.filter(status=status.COMPLETED, completed_at__gte=start, completed_at__lt=end,
            customer__salon=request.salon, customer__is_deleted=False).annotate(
            has_future=Exists(future)).filter(has_future=False).select_related("customer", "service").order_by("-completed_at","-pk")
        seen_customers = set()
        for appointment in recent[:40]:
            if appointment.customer_id not in seen_customers:
                seen_customers.add(appointment.customer_id)
                rebook_rows.append(appointment)
            if len(rebook_rows) == 6:
                break
    upcoming = day.filter(start_at__gte=now, status__in=[status.PENDING, status.CONFIRMED]).select_related(
        "customer", "service", "staff__membership__user").order_by("start_at", "pk")[:6]
    staff_rows = specialist_status_rows(request.salon, today, now)
    staff_rows.sort(key=lambda row: (not row["overdue"], {"busy": 0, "free": 1, "leave": 2, "off": 3}.get(row["key"], 4)))
    staff_counts = {key: sum(row["key"] == key for row in staff_rows) for key in ("free", "busy", "off", "leave")}
    opportunities = cancellation_opportunities(request.salon, today, now) if has_permission(membership, P_WAITLIST_MANAGE) and can_customers else []
    can_cash = has_permission(membership, P_PAYMENT_CREATE) and has_permission(membership, P_PAYMENT_VIEW)
    cash = None
    if can_cash:
        totals = cash_totals(request.salon, today)
        close = CashClose.scoped(request.salon).filter(day=today).first()
        outstanding = 0
        for appointment in day.filter(status=status.COMPLETED).select_related("package_use").prefetch_related("payments__refunds"):
            outstanding += int(appointment_payment_summary(appointment)["owed_toman"] > 0)
        cash = {
            "cash": totals["cash"], "card": totals["card"], "transfer": totals["transfer"],
            "total": sum(totals.values()), "close": close, "outstanding": outstanding,
            "changed_after_close": bool(close and (
                totals["cash"] != close.cash_received_toman or totals["card"] != close.card_received_toman
                or totals["transfer"] != close.transfer_received_toman)),
        }
    refresh = request.GET.get("rw_refresh") == "1"
    revisit_rows = service_revisit_due(request.salon, today, now) if can_customers and can_book else []
    customer_q, customer_rows = customer_preview(request, now, can_book) if can_customers and not refresh else ("", [])
    context = {
        "assistant_rows": recommendations(stats=stats, staff_rows=staff_rows, opportunities=opportunities, cash=cash, followup_count=followup_count, due_leads=due_leads, rebook_rows=rebook_rows),
        "checklist_groups": [] if refresh else checklist_context(request, today),
        "staff_rows": staff_rows, "active_staff_rows": [row for row in staff_rows if row["key"] in ("busy", "free")][:4], "staff_counts": staff_counts, "updated_at": now, "opportunities": opportunities,
        "revisit_rows": revisit_rows, "cash": cash, "customer_q": customer_q, "customer_rows": customer_rows, "rebook_rows": rebook_rows,
        "today_iso": today.isoformat(), "today_jalali": today_jalali_label(), "stats": stats, "metrics": metrics,
        "actions": actions, "alerts": [a for a in alerts if a["value"] and a["label"] not in ("پیگیری مشتریان", "مشتریان منتظر شروع خدمت", "پیگیری درخواست‌های سررسیدشده")],
        "upcoming": upcoming, "can_book": can_book, "can_customers": can_customers,
        "followup_count": followup_count, "pending_tasks": pending_tasks,
        "pending_handovers": pending_handovers, "my_task_count": my_tasks.count(),
        "task_rows": my_tasks.order_by("-priority", "due_on", "due_time", "pk")[:5],
        "handover_rows": inbox.select_related("sender").order_by("-created_at", "-pk")[:5],
        "waitlist_count": waitlist_count,
        "followups": followups.select_related("customer")[:5],
    }
    customer_form = getattr(request, "customer_create_form_override", None)
    if not refresh and has_permission(membership, P_CUSTOMER_CREATE) and (request.GET.get("create") == "1" or customer_form is not None) and request.GET.get("book") != "1" and getattr(request, "booking_form_override", None) is None:
        from apps.customers.forms import CustomerCreateForm
        from apps.customers.views import _customer_advanced_open
        context.update(form=customer_form if customer_form is not None else CustomerCreateForm(salon=request.salon), create_modal_open=True, reception_customer_create=True, advanced_open=_customer_advanced_open(customer_form) if customer_form is not None else False)
    booking_form = getattr(request, "booking_form_override", None)
    if not refresh and can_book and not context.get("create_modal_open"):
        from apps.appointments.booking import appointment_booking_context
        context.update(appointment_booking_context(request, form=booking_form, book_modal_open=request.GET.get("book") == "1" or booking_form is not None))
        # Preserve the search and return to the workspace after successful booking.
        from urllib.parse import urlencode
        context["booking_return_path"] = reverse("dashboard:home") + ("?" + urlencode({"customer_q": customer_q}) if customer_q else "")
    template = "dashboard/partials/rw_refresh.html" if refresh else "dashboard/receptionist_workspace.html"
    response = render(request, template, context)
    response["Cache-Control"] = "private, no-store"
    response["X-Reception-Workspace"] = "1"
    return response


def specialist_status_rows(salon, today, now):
    """Snapshot of actual service activity and configured working hours."""
    staff = list(StaffProfile.scoped(salon).filter(
        is_active=True, is_deleted=False, membership__is_active=True, membership__salon=salon,
        membership__role=SalonMembership.Role.SPECIALIST,
    ).select_related("membership__user").order_by("display_name", "pk"))
    weekday = (today.weekday() + 2) % 7
    hours = {h.staff_id: h for h in StaffWorkHours.scoped(salon).filter(weekday=weekday)}
    local_time = timezone.localtime(now).time()
    leaves = StaffTimeOff.objects.filter(
        start_date__lte=today, end_date__gte=today,
    ).filter(Q(start_time__isnull=True) | Q(start_time__lte=local_time, end_time__gt=local_time))
    opening_qs = SalonWorkHours.objects.filter(salon=salon)
    opening = opening_qs.filter(weekday=weekday).first()
    salon_closed = (opening is None and opening_qs.exists()) or (opening is not None and opening.is_closed)
    _, end = day_bounds(today)
    local_time = timezone.localtime(now).time()
    active = Appointment.scoped(salon).filter(
        status=Appointment.Status.CHECKED_IN, service_started_at__isnull=False,
    ).select_related("service").order_by("service_started_at", "pk")
    busy = {}
    for appt in active:
        busy.setdefault(appt.staff_id, appt)
    future = Appointment.scoped(salon).filter(
        start_at__gte=now, start_at__lt=end,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    ).select_related("service").order_by("start_at", "pk")
    next_by_staff = {}
    for appt in future:
        next_by_staff.setdefault(appt.staff_id, appt)
    rows = []
    for person in staff:
        h = hours.get(person.pk)
        current = busy.get(person.pk)
        nxt = next_by_staff.get(person.pk)
        if current:
            key, label = "busy", "در حال خدمت"
        elif leaves.filter(staff_id=person.pk, salon=salon).exists():
            key, label = "leave", "مرخصی"
        elif leaves.filter(staff_id__in=specialist_profile_ids(person)).exists():
            key, label = "busy", "در دسترس نیست"
        elif not h or h.is_closed or salon_closed:
            key, label = "off", "خارج از شیفت"
        elif not (max(h.start_time, opening.start_time if opening else h.start_time)
                  <= local_time < min(h.end_time, opening.end_time if opening else h.end_time)):
            key, label = "off", "خارج از شیفت"
        elif any(salon_busy_intervals(person, now, now + timedelta(microseconds=1))):
            # Only the opaque interval is visible to reception. Never attach
            # the foreign booking, personal note, or workplace to the row.
            key, label = "busy", "در دسترس نیست"
        else:
            key, label = "free", "در شیفت؛ بدون خدمت فعال"
        rows.append({
            "staff": person, "key": key, "label": label, "current": current,
            "next": nxt, "overdue": bool(current and current.end_at < now),
        })
    return rows


def customer_preview(request, now, can_book):
    scoped = Appointment.scoped(request.salon)
    status = Appointment.Status
    customer_q = request.GET.get("customer_q", "").strip()[:100]
    customer_rows = []
    if len(customer_q) >= 2:
        query = customer_q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        try:
            query = normalize_iran_mobile(query)
        except ValueError:
            pass
        customers = list(filter_customers(request.salon, q=query, ordering="name")[:8])
        ids = [customer.pk for customer in customers]
        appointments = scoped.filter(customer_id__in=ids).select_related("service", "staff")
        # Correlated lookups keep each preview bounded, even for long-lived customers.
        from django.db.models import OuterRef, Subquery
        latest = appointments.filter(customer_id=OuterRef("pk"), status=status.COMPLETED).order_by("-start_at", "-pk")
        future = appointments.filter(customer_id=OuterRef("pk"), start_at__gte=now,
            status__in=[status.PENDING, status.CONFIRMED, status.CHECKED_IN]).order_by("start_at", "pk")
        previews = Customer.scoped(request.salon).filter(pk__in=ids, is_deleted=False).annotate(
            last_service=Subquery(latest.values("service__name")[:1]),
            last_staff=Subquery(latest.values("staff__display_name")[:1]),
            next_at=Subquery(future.values("start_at")[:1]),
            next_service=Subquery(future.values("service__name")[:1]),
        )
        loyalty = {a.customer_id: a for a in LoyaltyAccount.scoped(request.salon).filter(customer_id__in=ids)}
        by_id = {customer.pk: customer for customer in previews}
        for pk in ids:
            customer = by_id.get(pk)
            if customer:
                customer_rows.append({
                    "customer": customer,
                    "complementary": complementary_services(request.salon, customer) if can_book else [],
                    "loyalty_points": loyalty[pk].points_balance if pk in loyalty else None,
                    "loyalty_tier": tier_for_points(loyalty[pk].points_balance).label_fa if pk in loyalty else "",
                    "last_day": to_jalali(timezone.localtime(customer.last_visit_at).date()) if customer.last_visit_at else "",
                    "next_day": to_jalali(timezone.localtime(customer.next_at).date()) if customer.next_at else "",
                })
    return customer_q, customer_rows


from apps.salons.decorators import salon_required
from django.views.decorators.http import require_GET


@salon_required
@require_GET
def customer_preview_fragment(request):
    membership = request.membership
    if not membership or membership.role != SalonMembership.Role.RECEPTIONIST or not has_permission(membership, P_APPOINTMENT_VIEW) or not has_permission(membership, P_CUSTOMER_VIEW):
        raise PermissionDenied
    can_book = has_permission(membership, P_APPOINTMENT_CREATE)
    q, rows = customer_preview(request, timezone.now(), can_book)
    response = render(request, "dashboard/partials/reception_customer_results.html", {
        "customer_q": q, "customer_rows": rows, "can_book": can_book,
        "cash": has_permission(membership, P_PAYMENT_CREATE) and has_permission(membership, P_PAYMENT_VIEW),
        "fragment_salon": str(request.salon.pk),
    })
    response["Cache-Control"] = "private, no-store"
    response["X-Reception-Fragment"] = "customer"
    response["X-Reception-Salon"] = str(request.salon.pk)
    return response
