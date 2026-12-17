from datetime import date, timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.appointments.models import Appointment
from apps.staff.models import StaffProfile
from apps.services.models import Service
from apps.appointments.services.confirmation import AppointmentConfirmError, confirm_pending_appointment
from apps.appointments.services.lifecycle import AppointmentLifecycleError, complete_appointment
from apps.audit.models import AuditLog
from apps.appointments.booking import appointment_booking_context
from apps.core.utils.dates import to_jalali
from apps.dashboard.role_services import get_reception_context, parse_dashboard_day, day_bounds
from django.utils import timezone
from django.db.models import Count
from django.db.models.functions import TruncDate
from apps.dashboard.nav import can_see_reception
from apps.reception.operations import day_operations
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions import require_role
from apps.salons.permissions_policy import (
    P_APPOINTMENT_CHECKIN,
    P_APPOINTMENT_COMPLETE,
    P_APPOINTMENT_CREATE,
    P_APPOINTMENT_UPDATE,
    P_PAYMENT_CREATE,
    P_PAYMENT_VIEW,
    P_STAFF_MANAGE,
    has_permission,
)


@salon_required
def desk(request):
    if not can_see_reception(request.membership) or not request.membership.is_active:
        raise PermissionDenied
    membership = request.membership
    day = parse_dashboard_day(request)
    service_id = request.GET.get("service")
    staff_id = request.GET.get("staff")
    try:
        service_pk = int(service_id) if service_id else None
    except (TypeError, ValueError):
        service_pk = None
    try:
        slot_staff_pk = int(staff_id) if staff_id else None
    except (TypeError, ValueError):
        slot_staff_pk = None
    if service_pk is not None and not 0 < service_pk < 2**63:
        service_pk = None
    if slot_staff_pk is not None and not 0 < slot_staff_pk < 2**63:
        slot_staff_pk = None
    # The desk has its own validated filters. Generic appointment filtering would
    # discard checked-in visits for the virtual waiting/serving statuses.
    base_qs = Appointment.scoped(request.salon).select_related("customer", "staff", "service")
    ctx = get_reception_context(
        request.salon,
        day,
        base_qs.prefetch_related("payments"),
        service_id=service_pk,
        slot_staff_id=slot_staff_pk,
    )
    # The booking-slot selection and the appointment board filter are separate.
    staff_options = StaffProfile.scoped(request.salon).filter(is_deleted=False).select_related("membership__user").order_by("pk")
    service_options = Service.scoped(request.salon).filter(is_deleted=False).order_by("name")
    board_staff_id = slot_staff_pk if slot_staff_pk and 0 < slot_staff_pk < 2**63 and staff_options.filter(pk=slot_staff_pk).exists() else None
    board_service_id = service_pk if service_pk and 0 < service_pk < 2**63 and service_options.filter(pk=service_pk).exists() else None
    # A mismatched pair must not silently filter away every appointment.
    # Preserve historical combinations when actual appointments exist.
    if board_staff_id and board_service_id:
        compatible = staff_options.filter(pk=board_staff_id, services__pk=board_service_id).exists()
        historical = base_qs.filter(staff_id=board_staff_id, service_id=board_service_id).exists()
        if not compatible and not historical:
            board_staff_id = None
    queue = ctx["queue"]
    if board_staff_id:
        queue = queue.filter(staff_id=board_staff_id)
    if board_service_id:
        queue = queue.filter(service_id=board_service_id)
    status_options = [
        ("pending", "در انتظار تأیید"), ("confirmed", "در انتظار ورود"),
        ("waiting", "منتظر شروع خدمت"), ("serving", "در حال دریافت خدمت"),
        ("completed", "تکمیل خدمت"), ("cancelled", "لغوشده"), ("no_show", "عدم حضور"),
    ]
    board_status = request.GET.get("status", "")
    if board_status not in dict(status_options):
        board_status = ""
    if board_status in ("waiting", "serving"):
        queue = queue.filter(status=Appointment.Status.CHECKED_IN,
                             service_started_at__isnull=board_status == "waiting")
    elif board_status:
        queue = queue.filter(status=board_status)
    ctx.update(board_status=board_status, board_status_options=status_options)
    ctx.update(day_operations(salon=request.salon, queue=queue))
    ctx["day_operations_summary"]["serving"] = queue.filter(status=Appointment.Status.CHECKED_IN, service_started_at__isnull=False).count()
    ctx.update(board_staff_options=staff_options, board_service_options=service_options,
               board_staff_id=board_staff_id, board_service_id=board_service_id,
               board_view="board" if request.GET.get("view") == "board" else "list")
    week_qs = base_qs
    if board_staff_id:
        week_qs = week_qs.filter(staff_id=board_staff_id)
    if board_service_id:
        week_qs = week_qs.filter(service_id=board_service_id)
    week_start = day - timedelta(days=(day.weekday() + 2) % 7)
    week_begin, _ = day_bounds(week_start)
    week_end, _ = day_bounds(week_start + timedelta(days=7))
    daily_counts = dict(week_qs.filter(start_at__gte=week_begin, start_at__lt=week_end)
        .exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW])
        .annotate(local_day=TruncDate("start_at", tzinfo=timezone.get_current_timezone()))
        .values("local_day").annotate(n=Count("pk")).values_list("local_day", "n"))
    lanes = [
        {"key": "pending", "title": "در انتظار تأیید", "icon": "hourglass", "rows": []},
        {"key": "confirmed", "title": "در انتظار ورود", "icon": "calendar-check", "rows": []},
        {"key": "checked_in", "title": "منتظر شروع خدمت", "icon": "hourglass", "rows": []},
        {"key": "serving", "title": "در حال دریافت خدمت", "icon": "scissors", "rows": []},
        {"key": "completed", "title": "تکمیل خدمت", "icon": "circle-check", "rows": []},
    ]
    by_status = {lane["key"]: lane for lane in lanes}
    closed = {"key": "closed", "title": "لغو و عدم حضور", "icon": "calendar-x", "rows": []}
    for row in ctx["day_operations"]:
        appointment = row["appointment"]
        key = "serving" if appointment.status == Appointment.Status.CHECKED_IN and appointment.service_started_at else appointment.status
        by_status.get(key, closed)["rows"].append(row)
    if closed["rows"]:
        lanes.append(closed)
    ctx["reception_lanes"] = lanes
    ctx["reception_week_days"] = [
        {
            "iso": (week_start + timedelta(days=offset)).isoformat(),
            "day": week_start + timedelta(days=offset),
            "jalali_day": int(to_jalali(week_start + timedelta(days=offset)).split("/")[-1]),
            "selected": week_start + timedelta(days=offset) == day,
            "today": week_start + timedelta(days=offset) == timezone.localdate(),
            "count": daily_counts.get(week_start + timedelta(days=offset), 0),
        }
        for offset in range(7)
    ]
    ctx.update(
        {
            "day_jalali": to_jalali(day),
            "can_confirm": has_permission(membership, P_APPOINTMENT_UPDATE),
            "can_complete": has_permission(membership, P_APPOINTMENT_COMPLETE),
            "can_payment_create": has_permission(membership, P_PAYMENT_CREATE),
            "can_view_invoices": has_permission(membership, P_PAYMENT_VIEW),
            "can_issue_invoice": (
                has_permission(membership, P_PAYMENT_CREATE)
                and has_permission(membership, P_PAYMENT_VIEW)
            ),
            "can_checkin": has_permission(membership, P_APPOINTMENT_CHECKIN),
            "can_manage_staff": has_permission(membership, P_STAFF_MANAGE),
            "prev_day": (day - timedelta(days=1)).isoformat(),
            "next_day": (day + timedelta(days=1)).isoformat(),
            "can_book_appointment": has_permission(membership, P_APPOINTMENT_CREATE),
        }
    )
    booking_form = getattr(request, "booking_form_override", None)
    if ctx["can_book_appointment"]:
        ctx.update(
            appointment_booking_context(
                request,
                form=booking_form,
                book_modal_open=request.GET.get("book") == "1" or booking_form is not None,
            )
        )
    return render(request, "dashboard/reception_desk.html", ctx)


def _return_to_desk(request):
    """Use a validated date, never a user-supplied redirect destination."""
    raw = request.POST.get("day", "")
    try:
        day = date.fromisoformat(raw)
        if not 1900 <= day.year <= 2200:
            raise ValueError
    except (TypeError, ValueError):
        return redirect("reception:desk")
    params = {"day": day.isoformat()}
    for key in ("staff", "service"):
        value = request.POST.get(key, "")
        if value.isascii() and value.isdigit() and len(value) <= 18:
            params[key] = value
    if request.POST.get("view") in ("list", "board"):
        params["view"] = request.POST["view"]
    if request.POST.get("status") in ("pending", "confirmed", "waiting", "serving", "completed", "cancelled", "no_show"):
        params["status"] = request.POST["status"]
    return redirect(reverse("reception:desk") + "?" + urlencode(params))


def _audit_transition(request, appointment, title, previous):
    AuditLog.objects.create(
        salon=request.salon, actor=request.user, action=AuditLog.Action.UPDATE,
        entity_type="appointment", entity_id=str(appointment.pk), message=title,
        metadata={"from": previous, "to": appointment.status},
    )


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
@require_http_methods(["POST"])
def quick_confirm(request, pk):
    if not has_permission(request.membership, P_APPOINTMENT_UPDATE):
        raise PermissionDenied
    with transaction.atomic():
        appointment = get_object_or_404(
            Appointment.scoped(request.salon).select_for_update(), pk=pk,
        )
        previous = appointment.status
        try:
            appointment, changed = confirm_pending_appointment(
                salon=request.salon, appointment_id=pk,
            )
        except AppointmentConfirmError as exc:
            messages.error(request, str(exc))
        else:
            if changed:
                _audit_transition(request, appointment, "تأیید نوبت در پذیرش", previous)
                messages.success(request, "نوبت تأیید شد.")
            else:
                messages.info(request, "این نوبت قبلاً تأیید شده است.")
    return _return_to_desk(request)


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
@require_http_methods(["POST"])
def quick_checkin(request, pk):
    if not has_permission(request.membership, P_APPOINTMENT_CHECKIN):
        raise PermissionDenied
    with transaction.atomic():
        appt = get_object_or_404(
            Appointment.scoped(request.salon).select_for_update(), pk=pk,
        )
        if appt.status == Appointment.Status.CONFIRMED:
            previous = appt.status
            appt.status = Appointment.Status.CHECKED_IN
            appt.save(update_fields=["status", "updated_at"])
            _audit_transition(request, appt, "ثبت ورود مشتری در پذیرش", previous)
            messages.success(request, "ورود مشتری ثبت شد.")
        elif appt.status == Appointment.Status.CHECKED_IN:
            messages.info(request, "ورود این مشتری قبلاً ثبت شده است.")
        elif appt.status == Appointment.Status.PENDING:
            messages.error(request, "ابتدا این نوبت را تأیید کنید.")
        else:
            messages.error(request, "نوبت در وضعیت قابل پذیرش نیست.")
    return _return_to_desk(request)


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
@require_http_methods(["POST"])
def quick_complete(request, pk):
    if not has_permission(request.membership, P_APPOINTMENT_COMPLETE):
        raise PermissionDenied
    with transaction.atomic():
        appointment = get_object_or_404(
            Appointment.scoped(request.salon).select_for_update(), pk=pk,
        )
        previous = appointment.status
        if previous == Appointment.Status.COMPLETED:
            messages.info(request, "این مراجعه قبلاً تکمیل شده است.")
        elif previous not in (Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN):
            messages.error(request, "فقط نوبت تأییدشده یا پذیرش‌شده قابل تکمیل است.")
        else:
            try:
                completed = complete_appointment(
                    salon=request.salon, appointment_id=appointment.pk,
                )
            except AppointmentLifecycleError as exc:
                messages.error(request, str(exc))
            else:
                _audit_transition(request, completed, "تکمیل مراجعه در پذیرش", previous)
                messages.success(request, "خدمت تکمیل شد؛ برای تسویه به صندوق مراجعه کنید.")
    if request.POST.get("origin") == "solo_workspace" and request.membership.role == SalonMembership.Role.OWNER:
        from apps.salons.entitlements import entitlements_for
        if entitlements_for(request.salon).is_solo:
            # Checkout is explicit; completion alone never records a receipt.
            if request.POST.get("after") == "checkout" and has_permission(request.membership, P_PAYMENT_CREATE):
                from apps.finance.models import InvoiceLine
                from apps.packages.models import PackageSessionUse
                from apps.customers.models import Customer
                current = Appointment.scoped(request.salon).filter(pk=pk, status=Appointment.Status.COMPLETED).first()
                if current and Customer.scoped(request.salon).filter(pk=current.customer_id, is_deleted=False).exists():
                    line = InvoiceLine.scoped(request.salon).filter(appointment=current, invoice__salon=request.salon).first()
                    if line:
                        if has_permission(request.membership, P_PAYMENT_VIEW):
                            return redirect("finance:invoice_detail", invoice_id=line.invoice_id)
                    elif not PackageSessionUse.objects.filter(appointment=current).exists():
                        return redirect(reverse("finance:checkout", kwargs={"customer_id": current.customer_id}) + "?" + urlencode({"appointment": current.pk}))
            return redirect(reverse("dashboard:home") + "?" + urlencode({"day": timezone.localtime(appointment.start_at).date().isoformat()}))
    return _return_to_desk(request)


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
@require_http_methods(["POST"])
def quick_start(request, pk):
    if not has_permission(request.membership, P_APPOINTMENT_CHECKIN):
        raise PermissionDenied
    with transaction.atomic():
        # Serialize service starts for the same specialist.
        appointment = get_object_or_404(Appointment.scoped(request.salon), pk=pk)
        get_object_or_404(StaffProfile.scoped(request.salon).select_for_update(), pk=appointment.staff_id)
        appointment = get_object_or_404(Appointment.scoped(request.salon).select_for_update(), pk=pk)
        if appointment.status != Appointment.Status.CHECKED_IN:
            messages.error(request, "ابتدا ورود مشتری را ثبت کنید.")
        elif appointment.service_started_at:
            messages.info(request, "شروع خدمت قبلاً ثبت شده است.")
        elif Appointment.scoped(request.salon).filter(
            staff_id=appointment.staff_id, status=Appointment.Status.CHECKED_IN,
            service_started_at__isnull=False,
        ).exclude(pk=pk).exists():
            messages.error(request, "متخصص هنوز در حال ارائه خدمت به مشتری دیگری است.")
        else:
            appointment.service_started_at = timezone.now()
            appointment.save(update_fields=["service_started_at", "updated_at"])
            _audit_transition(request, appointment, "شروع خدمت در پذیرش", appointment.status)
            messages.success(request, "شروع خدمت ثبت شد.")
    return _return_to_desk(request)

