from datetime import date, datetime, time, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.appointments.booking import (
    appointment_booking_context,
    appointment_booking_form,
    render_booking_host,
    safe_booking_return_path,
)
from apps.appointments.forms import AppointmentForm
from apps.appointments.models import Appointment
from apps.appointments.services.lifecycle import AppointmentLifecycleError, cancel_appointment, complete_appointment
from apps.dashboard.role_services import appointment_payment_summary
from apps.packages.models import CustomerPackage
from apps.finance.ledger import payment_refunded
from apps.finance.models import MaterialCost
from django.db.models import F
from apps.salons.permissions_policy import P_INVENTORY_MANAGE, P_PACKAGE_MANAGE
from apps.appointments.services.scheduling import SchedulingError, create_appointment
from apps.core.utils.dates import (
    JALALI_MONTH_NAMES_FA,
    add_jalali_months,
    date_in_jalali_month,
    gregorian_bounds_for_jalali_month,
    jalali_month_query_value,
    parse_jalali_month_param,
    to_jalali,
)
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.staff.calendar_colors import resolve_staff_calendar_color, staff_color_map
from apps.staff.models import StaffProfile
from apps.salons.permissions import require_role
from apps.finance.services import create_appointment_deposit
from apps.salons.permissions_policy import (
    P_APPOINTMENT_CANCEL,
    P_APPOINTMENT_CHECKIN,
    P_APPOINTMENT_COMPLETE,
    P_APPOINTMENT_CREATE,
    P_APPOINTMENT_UPDATE,
    P_APPOINTMENT_VIEW,
    P_PAYMENT_CREATE,
    has_permission,
    require_permission,
)


def _calendar_staff_ids(request):
    ids = set()
    for value in request.GET.getlist("staff"):
        try:
            sid = int(value)
            if 0 < sid <= 9223372036854775807:
                ids.add(sid)
        except (TypeError, ValueError):
            continue
    return list(StaffProfile.scoped(request.salon).filter(
        pk__in=ids, is_deleted=False
    ).order_by("pk").values_list("pk", flat=True))


def _appointment_qs(request):
    qs = Appointment.scoped(request.salon).select_related("customer", "staff", "service")
    if request.membership.role == SalonMembership.Role.SPECIALIST:
        profile = getattr(request.membership, "staff_profile", None)
        if profile and profile.salon_id == request.salon.pk and profile.is_active and not profile.is_deleted:
            qs = qs.filter(staff=profile)
        else:
            qs = qs.none()
    status = request.GET.get("status")
    staff_ids = _calendar_staff_ids(request)
    if staff_ids:
        qs = qs.filter(staff_id__in=staff_ids)
    if status:
        qs = qs.filter(status=status)
    return qs


@salon_required
@require_permission(P_APPOINTMENT_VIEW)
def calendar_day(request):
    from apps.appointments.services.calendar_month import (
        build_jalali_month_grid,
        staff_dots_by_day,
    )
    today = timezone.localdate()
    membership = request.membership

    selected_day: date | None = None
    day_str = request.GET.get("day")
    if day_str:
        try:
            selected_day = datetime.strptime(day_str, "%Y-%m-%d").date()
        except ValueError:
            selected_day = None

    month_fallback = selected_day or today
    jy, jm = parse_jalali_month_param(request.GET.get("month"), month_fallback)
    if selected_day and not date_in_jalali_month(selected_day, jy, jm):
        selected_day = None

    if selected_day is None and date_in_jalali_month(today, jy, jm):
        selected_day = today

    month_start, month_end = gregorian_bounds_for_jalali_month(jy, jm)
    range_start = timezone.make_aware(datetime.combine(month_start, datetime.min.time()))
    range_end = timezone.make_aware(datetime.combine(month_end + timedelta(days=1), datetime.min.time()))

    if selected_day is None:
        selected_day = month_start

    month_qs = _appointment_qs(request).filter(
        start_at__gte=range_start,
        start_at__lt=range_end,
    )
    if membership.role == SalonMembership.Role.SPECIALIST:
        profile = getattr(membership, "staff_profile", None)
        if profile:
            month_qs = month_qs.filter(staff=profile)
        else:
            month_qs = month_qs.none()

    month_appointments = list(month_qs.select_related("customer", "staff", "service").order_by("start_at"))
    from collections import Counter
    day_counts = Counter(timezone.localtime(a.start_at).date() for a in month_appointments)
    dots = staff_dots_by_day(month_appointments)

    day_appointments = []
    if selected_day:
        day_appointments = [
            a
            for a in month_appointments
            if timezone.localtime(a.start_at).date() == selected_day
        ]

    prev_jy, prev_jm = add_jalali_months(jy, jm, -1)
    next_jy, next_jm = add_jalali_months(jy, jm, 1)
    month_param = jalali_month_query_value(jy, jm)
    prev_month_param = jalali_month_query_value(prev_jy, prev_jm)
    next_month_param = jalali_month_query_value(next_jy, next_jm)

    def day_param_for_month(target_jy: int, target_jm: int) -> str:
        if selected_day and date_in_jalali_month(selected_day, target_jy, target_jm):
            return f"&day={selected_day.isoformat()}"
        return ""

    filter_staff_ids = _calendar_staff_ids(request)
    filter_staff_id = filter_staff_ids[0] if len(filter_staff_ids) == 1 else None
    staff_suffix = "".join(f"&staff={sid}" for sid in filter_staff_ids)

    calendar_staff_qs = StaffProfile.scoped(request.salon).filter(
        is_deleted=False,
        is_active=True,
        is_bookable=True,
    )
    if membership.role == SalonMembership.Role.SPECIALIST:
        profile = getattr(membership, "staff_profile", None)
        if profile:
            calendar_staff_qs = calendar_staff_qs.filter(pk=profile.pk)
        else:
            calendar_staff_qs = calendar_staff_qs.none()

    from apps.salons.entitlements import entitlements_for
    if membership.role == SalonMembership.Role.OWNER and entitlements_for(request.salon).is_solo:
        from apps.staff.models import GuestVisit
        guest_ids = GuestVisit.scoped(request.salon).filter(day__range=(month_start, month_end), cancelled=False, guest__salon=request.salon).values("guest_id")
        calendar_staff_qs = calendar_staff_qs | StaffProfile.scoped(request.salon).filter(guest_id__in=guest_ids, is_deleted=False)
    calendar_staff = list(calendar_staff_qs.select_related("membership__user", "guest").distinct().order_by("display_name"))
    colors_by_staff = staff_color_map(calendar_staff)

    selected_staff = None
    if filter_staff_id:
        selected_staff = next((s for s in calendar_staff if s.pk == filter_staff_id), None)
    selected_staff_color = resolve_staff_calendar_color(selected_staff) if selected_staff else None

    show_staff_filter = membership.role != SalonMembership.Role.SPECIALIST and len(calendar_staff) > 0
    staff_filter_label = selected_staff.full_display_name if selected_staff else (f"{len(filter_staff_ids)} متخصص" if filter_staff_ids else "همه متخصصان")

    _STAFF_Q_UNSET = object()

    def calendar_query(
        *,
        month: str | None = None,
        day: date | None = None,
        staff_id: int | None | object = _STAFF_Q_UNSET,
    ) -> str:
        parts = [f"month={month or month_param}"]
        d = day if day is not None else selected_day
        if d:
            parts.append(f"day={d.isoformat()}")
        if staff_id is _STAFF_Q_UNSET:
            parts.extend(f"staff={sid}" for sid in filter_staff_ids)
        elif staff_id:
            parts.append(f"staff={staff_id}")
        return "&".join(parts)

    can_book = has_permission(membership, P_APPOINTMENT_CREATE)
    calendar_month = build_jalali_month_grid(
        jy,
        jm,
        today=today,
        selected_day=selected_day,
        dots_by_day=dots,
        staff_colors=colors_by_staff,
        selected_staff_color=selected_staff_color,
    )

    from apps.staff.guest_calendar import guest_calendar_context
    guest_ctx = guest_calendar_context(request, month_start, month_end, selected_day, filter_staff_ids or None)
    for cell in calendar_month["cells"]:
        if not cell["pad"]:
            cell["count"] = day_counts[cell["gregorian"]]
            cell["guest_count"] = guest_ctx.get("guest_presence_counts", {}).get(cell["gregorian"], 0)
    today_year, today_month, today_day = (int(part) for part in to_jalali(today).split("/"))
    weekday_names = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")
    calendar_today_label = f"{weekday_names[today.weekday()]} {today_day} {JALALI_MONTH_NAMES_FA[today_month - 1]} {today_year}"
    ctx = {
        **guest_ctx,
        "calendar_today_label": calendar_today_label,
        "calendar_month_total": len(month_appointments),
        "calendar_day_total": len(day_appointments),
        "calendar_pending": sum(a.status == Appointment.Status.PENDING for a in day_appointments),
        "calendar_completed": sum(a.status == Appointment.Status.COMPLETED for a in day_appointments),
        "calendar_today_href": "?" + calendar_query(month=jalali_month_query_value(today_year, today_month), day=today),
        "calendar_week_start": (selected_day - timedelta(days=(selected_day.weekday()+2)%7)).isoformat(),
        "month_day_query": f"month={month_param}{staff_suffix}",
        "can_book_appointment": can_book,
        "jalali_year": jy,
        "jalali_month": jm,
        "jalali_month_name": JALALI_MONTH_NAMES_FA[jm - 1],
        "month_param": month_param,
        "prev_month_href": f"?month={prev_month_param}{staff_suffix}",
        "next_month_href": f"?month={next_month_param}{staff_suffix}",
        "calendar_month": calendar_month,
        "selected_day": selected_day,
        "day_jalali": to_jalali(selected_day) if selected_day else "",
        "appointments": day_appointments,
        "staff_suffix": staff_suffix,
        "month_query": calendar_query(),
        "calendar_staff": calendar_staff,
        "calendar_staff_colors": colors_by_staff,
        "selected_staff": selected_staff,
        "selected_staff_id": filter_staff_id,
        "selected_staff_ids": filter_staff_ids,
        "show_staff_filter": show_staff_filter,
        "staff_filter_label": staff_filter_label,
        "show_staff_legend": False,
        "staff_filter_all_query": calendar_query(staff_id=None),
        "staff_filter_queries": {s.pk: calendar_query(staff_id=s.pk) for s in calendar_staff},
    }
    booking_form = getattr(request, "booking_form_override", None)
    if can_book and (membership.role in (SalonMembership.Role.RECEPTIONIST, SalonMembership.Role.SPECIALIST) or guest_ctx.get("guest_calendar") or request.GET.get("book") == "1" or booking_form is not None):
        ctx.update(
            appointment_booking_context(
                request,
                form=booking_form,
                book_modal_open=request.GET.get("book") == "1" or booking_form is not None,
            )
        )
    return render(request, "appointments/calendar_day.html", ctx)


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
def calendar_week(request):
    week_start_str = request.GET.get("week")
    if week_start_str:
        try:
            week_start = datetime.strptime(week_start_str, "%Y-%m-%d").date()
        except ValueError:
            week_start = timezone.localdate()
    else:
        today = timezone.localdate()
        week_start = today - timedelta(days=(today.weekday() + 2) % 7)

    days = [week_start + timedelta(days=i) for i in range(7)]
    range_start = timezone.make_aware(datetime.combine(days[0], datetime.min.time()))
    range_end = range_start + timedelta(days=7)
    appointments = list(
        _appointment_qs(request)
        .filter(start_at__gte=range_start, start_at__lt=range_end)
        .order_by("start_at")
    )
    by_day = {d: [] for d in days}
    for appt in appointments:
        local_day = timezone.localtime(appt.start_at).date()
        if local_day in by_day:
            by_day[local_day].append(appt)

    from apps.staff.models import StaffProfile

    staff_list = StaffProfile.scoped(request.salon).filter(is_active=True, is_deleted=False)
    if request.membership.role == SalonMembership.Role.SPECIALIST:
        profile = getattr(request.membership, 'staff_profile', None)
        staff_list = staff_list.filter(pk=profile.pk) if profile and profile.salon_id == request.salon.pk else staff_list.none()
    today = timezone.localdate()
    hours = list(range(8, 22))
    from apps.staff.guest_calendar import guest_calendar_context
    try:
        guest_staff_id = int(request.GET.get("staff", ""))
    except (ValueError, TypeError):
        guest_staff_id = None
    guest_ctx = guest_calendar_context(request, days[0], days[-1], staff_id=guest_staff_id)
    return render(
        request,
        "appointments/calendar_week.html",
        {
            **guest_ctx,
            "week_start": week_start,
            "week_end": days[-1],
            "days": days,
            "by_day": by_day,
            "staff_list": staff_list,
            "hours": hours,
            "today": today,
            "prev_week": (week_start - timedelta(days=7)).isoformat(),
            "next_week": (week_start + timedelta(days=7)).isoformat(),
        },
    )


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
def appointment_list(request):
    qs = _appointment_qs(request).order_by("-start_at")[:100]
    return render(request, "appointments/list.html", {"appointments": qs})


def _render_customer_detail_booking_error(request, customer_id: int, form):
    from apps.customers.views import _customer_detail_context, _get_customer

    customer = _get_customer(request, customer_id)
    ctx = _customer_detail_context(
        request,
        customer,
        appointment_form=form,
        book_modal_open=True,
    )
    return render(request, "customers/detail.html", ctx)


@salon_required
@require_permission(P_APPOINTMENT_CREATE)
def appointment_create(request):
    membership = request.membership
    specialist = membership.role == SalonMembership.Role.SPECIALIST
    if specialist and not StaffProfile.scoped(request.salon).filter(membership=membership,
            is_active=True, is_deleted=False, is_bookable=True).exists():
        raise PermissionDenied
    if request.method == "GET" and not specialist:
        customer_id = request.GET.get("customer")
        if customer_id and request.GET.get("book") != "1":
            try:
                cid = int(customer_id)
                params = request.GET.copy()
                params.pop("customer", None)
                params["book"] = "1"
                qs = params.urlencode()
                return redirect(f"{reverse('customers:detail', kwargs={'pk': cid})}?{qs}" if qs else f"{reverse('customers:detail', kwargs={'pk': cid})}?book=1")
            except (TypeError, ValueError):
                pass

    if request.method == "POST":
        booking_data = request.POST.copy()
        if specialist:
            booking_data.setdefault("status", Appointment.Status.PENDING)
        form = appointment_booking_form(request, data=booking_data)
        if form.is_valid():
            data = form.cleaned_data
            try:
                with transaction.atomic():
                    customer = form.resolve_customer(actor=request.user)
                    appt = create_appointment(
                        salon=request.salon,
                        customer=customer,
                        staff=data["staff"],
                        service=data["service"],
                        start=data["start_at"],
                        actor=request.user,
                        notes=data.get("notes", ""),
                        status=Appointment.Status.PENDING if specialist else (data.get("status") or Appointment.Status.CONFIRMED),
                    )
                    deposit = data.get("deposit_amount_toman") or 0
                    if deposit > 0:
                        create_appointment_deposit(
                            salon=request.salon,
                            customer=customer,
                            appointment=appt,
                            amount_toman=deposit,
                            method=data["deposit_method"],
                        )
                messages.success(request, f"نوبت ثبت شد. کد: {appt.tracking_code}")
                return_path = safe_booking_return_path(request.POST.get("booking_return_path"))
                if specialist:
                    return redirect("dashboard:specialist_section", section="appointments")
                if return_path:
                    return redirect(return_path)
                return redirect("appointments:detail", pk=appt.pk)
            except ValidationError as exc:
                msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
                form.add_error(None, msg)
        return_path = safe_booking_return_path(request.POST.get("booking_return_path"))
        if specialist:
            return render_booking_host(request, reverse("dashboard:specialist_section", kwargs={"section":"appointments"}), form)
        if return_path and return_path != reverse("appointments:create"):
            return render_booking_host(request, return_path, form)
        from_customer = request.POST.get("from_customer_detail")
        if from_customer:
            try:
                return _render_customer_detail_booking_error(request, int(from_customer), form)
            except (TypeError, ValueError, Http404):
                pass
        ctx = appointment_booking_context(request, form=form, book_modal_open=True)
        return render(request, "appointments/form.html", ctx)
    else:
        form = appointment_booking_form(request)
    ctx = appointment_booking_context(request, form=form, book_modal_open=True)
    return render(request, "appointments/form.html", ctx)


@salon_required
@require_permission(P_APPOINTMENT_VIEW)
def appointment_detail(request, pk):
    if request.membership.role == SalonMembership.Role.SPECIALIST:
        return _specialist_appointment_detail(request, pk)
    if not request.membership.is_active or request.membership.role not in (SalonMembership.Role.OWNER, SalonMembership.Role.MANAGER, SalonMembership.Role.RECEPTIONIST):
        raise PermissionDenied
    appt = get_object_or_404(
        _appointment_qs(request).select_related(
            "invoice_line", "package_use__customer_package__package",
        ).prefetch_related("payments__refunds"),
        pk=pk,
    )
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "cancel" and not has_permission(request.membership, P_APPOINTMENT_CANCEL):
            raise PermissionDenied
        if action == "complete" and not has_permission(request.membership, P_APPOINTMENT_COMPLETE):
            raise PermissionDenied
        try:
            if action == "cancel":
                cancel_appointment(salon=request.salon, appointment_id=appt.pk)
                messages.success(request, "نوبت لغو شد.")
            elif action == "complete":
                complete_appointment(salon=request.salon, appointment_id=appt.pk)
                messages.success(request, "مراجعه تکمیل شد.")
        except (AppointmentLifecycleError, ValidationError) as exc:
            messages.error(request, exc.messages[0] if isinstance(exc, ValidationError) else str(exc))
        return redirect("appointments:detail", pk=pk)
    payment = appointment_payment_summary(appt)
    invoice_line = getattr(appt, "invoice_line", None)
    can_payment = has_permission(request.membership, P_PAYMENT_CREATE)
    can_inventory = has_permission(request.membership, P_INVENTORY_MANAGE)
    can_package = has_permission(request.membership, P_PACKAGE_MANAGE)
    package_use = getattr(appt, "package_use", None)
    active_package_use = package_use if package_use and package_use.reversed_at is None else None
    # A fully refunded receipt can be replaced by package coverage; any live
    # receipt or discount must be resolved in finance first.
    payment_activity = any(
        int(p.discount_toman) > 0
        or int(p.paid_amount_toman) > payment_refunded(p)
        for p in appt.payments.all()
    )
    available_packages = []
    if can_package and appt.status == Appointment.Status.COMPLETED and not invoice_line and not package_use and not payment_activity:
        available_packages = list(
            CustomerPackage.scoped(request.salon).filter(
                customer_id=appt.customer_id,
                expires_at__gt=timezone.now(),
                sessions_used__lt=F("sessions_total"),
            ).select_related("package").order_by("expires_at", "pk")[:25]
        )
    material_costs = list(
        MaterialCost.scoped(request.salon).filter(appointment=appt)
        .select_related("movement__item").order_by("-created_at")
    ) if can_inventory else []
    can_cancel = (
        has_permission(request.membership, P_APPOINTMENT_CANCEL)
        and appt.status in (
            Appointment.Status.PENDING, Appointment.Status.CONFIRMED,
            Appointment.Status.CHECKED_IN,
        )
        and not invoice_line and payment["paid_toman"] == 0
    )
    return render(request, "appointments/detail.html", {
        "appointment": appt,
        "payment_summary": payment,
        "invoice_id": invoice_line.invoice_id if invoice_line else None,
        "can_cancel": can_cancel,
        "can_reschedule": (
            has_permission(request.membership, P_APPOINTMENT_UPDATE)
            and appt.status in (Appointment.Status.PENDING, Appointment.Status.CONFIRMED)
        ),
        "can_confirm": has_permission(request.membership, P_APPOINTMENT_UPDATE),
        "can_checkin": has_permission(request.membership, P_APPOINTMENT_CHECKIN),
        "can_complete": has_permission(request.membership, P_APPOINTMENT_COMPLETE),
        "can_payment_create": can_payment,
        "can_inventory_manage": can_inventory,
        "can_package_manage": can_package,
        "active_package_use": active_package_use,
        "available_packages": available_packages,
        "material_costs": material_costs,
        "material_cost_total": sum(c.cost_toman for c in material_costs),
    })


def _specialist_appointment_detail(request, pk):
    from django.http import HttpResponseNotAllowed, JsonResponse
    from apps.appointments.services.lifecycle import specialist_service_action
    profile = StaffProfile.scoped(request.salon).filter(
        membership=request.membership, is_active=True, is_deleted=False
    ).first()
    if profile is None:
        raise PermissionDenied
    appt = get_object_or_404(Appointment.scoped(request.salon).filter(staff=profile).select_related("customer", "service"), pk=pk)
    if request.method == "POST":
        action = request.POST.get("action")
        if action in ("checkin", "start", "notes"):
            if not has_permission(request.membership, P_APPOINTMENT_CHECKIN):
                raise PermissionDenied
        elif action == "finish":
            if not has_permission(request.membership, P_APPOINTMENT_COMPLETE):
                raise PermissionDenied
        else:
            raise PermissionDenied
        async_notes = action == "notes" and request.headers.get("X-BeautyOS-Notes") == "1"
        try:
            specialist_service_action(salon=request.salon, staff=profile, appointment_id=appt.pk, action=action, notes=request.POST.get("notes", ""))
            if async_notes:
                return JsonResponse({"ok": True, "message": "یادداشت ذخیره شد."})
            messages.success(request, "عملیات ثبت شد.")
        except AppointmentLifecycleError as exc:
            if async_notes:
                return JsonResponse({"ok": False, "message": str(exc)}, status=400)
            messages.error(request, str(exc))
        return redirect("appointments:detail", pk=pk)
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET", "POST"])
    history = Appointment.scoped(request.salon).filter(
        staff=profile, customer_id=appt.customer_id, status=Appointment.Status.COMPLETED
    ).exclude(pk=appt.pk).select_related("service").order_by("-start_at")[:20]
    # Scheduled and actual times are separate: never infer actual work from a booking.
    actual_start = appt.service_started_at
    actual_end = appt.completed_at
    # Legacy records may contain a completion on an earlier calendar day.
    # Do not invent timestamps or modify financial history while rendering.
    if actual_end and (
        timezone.localtime(actual_end).date() < timezone.localtime(appt.start_at).date()
        or (actual_start and actual_end < actual_start)
    ):
        actual_end = None
    duration_minutes = None
    if actual_start and actual_end:
        duration_minutes = int((actual_end - actual_start).total_seconds() // 60)
    return render(request, "appointments/specialist_detail.html", {
        "appointment": appt,
        "history": history,
        "actual_start": actual_start,
        "actual_end": actual_end,
        "duration_minutes": duration_minutes,
    })


@salon_required
@require_permission(P_APPOINTMENT_UPDATE)
def appointment_reschedule(request, pk):
    """Tenant-scoped, permission-checked POST endpoint for changing booking time."""
    from django.http import HttpResponseNotAllowed
    from django.utils.dateparse import parse_datetime
    from apps.appointments.services.scheduling import reschedule_appointment

    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    appointment = get_object_or_404(Appointment.scoped(request.salon), pk=pk)
    if request.membership.role == SalonMembership.Role.SPECIALIST:
        profile = getattr(request.membership, "staff_profile", None)
        if profile is None or appointment.staff_id != profile.pk:
            raise PermissionDenied
    value = (request.POST.get("start_at") or "").strip()
    # The Jalali picker supplies an ISO day and a separate clock.
    # Reconstruct the timestamp even when the JavaScript submit handler is absent.
    if not value:
        day = (request.POST.get("reschedule_day") or "").strip()
        clock = (request.POST.get("reschedule_time") or "").strip()
        if day and clock:
            value = f"{day}T{clock}"
    try:
        start = parse_datetime(value)
    except (TypeError, ValueError):
        start = None
    if start is None:
        messages.error(request, "تاریخ و ساعت جدید معتبر نیست.")
        return redirect("appointments:detail", pk=pk)
    if timezone.is_naive(start):
        start = timezone.make_aware(start, timezone.get_current_timezone())
    try:
        reschedule_appointment(
            salon=request.salon, appointment_id=pk, start=start, actor=request.user,
        )
        messages.success(request, "زمان نوبت با موفقیت تغییر کرد.")
    except SchedulingError as exc:
        messages.error(request, exc.messages[0] if exc.messages else str(exc))
    return redirect("appointments:detail", pk=pk)
