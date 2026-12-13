"""Solo daily operations, using the existing owner and tenant authorization."""
from django.db.models import Exists, OuterRef, Subquery
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.dashboard.role_services import day_bounds
from apps.staff.models import StaffProfile, SpecialistTask


def render_solo_workspace(request, ctx):
    salon = request.salon
    day = ctx["selected_day"]
    start, end = day_bounds(day)
    profile = StaffProfile.scoped(salon).filter(membership=request.membership, is_deleted=False).first()
    appointments = Appointment.scoped(salon).filter(start_at__gte=start, start_at__lt=end)
    active = appointments.filter(status__in=[
        Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN,
    ])
    # Include the entire business schedule, including historical/guest records.
    next_appt = active.filter(start_at__gte=timezone.now()).select_related("customer", "service", "staff").order_by("start_at", "pk").first()
    tasks = SpecialistTask.scoped(salon).filter(staff=profile, completed=False, due_date__lte=day).order_by("due_date", "pk")[:5] if profile else []
    ready = bool(profile and profile.is_active and profile.is_bookable and profile.services.filter(salon=salon, is_active=True, is_deleted=False).exists()
                 and profile.work_hours.filter(is_closed=False).exists())
    from apps.finance.models import InvoiceLine
    from apps.packages.models import PackageSessionUse
    from apps.salons.permissions_policy import P_APPOINTMENT_COMPLETE, P_PAYMENT_CREATE, P_PAYMENT_VIEW, has_permission
    invoice_lines = InvoiceLine.scoped(salon).filter(appointment_id=OuterRef("pk"), invoice__salon=salon)
    schedule = appointments.exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]).select_related("customer", "service", "staff").annotate(
        solo_invoice_id=Subquery(invoice_lines.values("invoice_id")[:1]),
        solo_package_used=Exists(PackageSessionUse.objects.filter(appointment_id=OuterRef("pk"))),
    ).order_by("start_at", "pk")[:8]
    ctx.update({
        "solo_workspace": True,
        "solo_profile": profile,
        "solo_ready": ready,
        "solo_remaining": active.count(),
        "solo_next": next_appt,
        "solo_schedule": schedule,
        "solo_can_complete": has_permission(request.membership, P_APPOINTMENT_COMPLETE),
        "solo_today": day == timezone.localdate(),
        "solo_can_checkout": has_permission(request.membership, P_PAYMENT_CREATE),
        "solo_can_view_invoice": has_permission(request.membership, P_PAYMENT_VIEW),
        "solo_tasks": tasks,
        "solo_booking_url": reverse("appointments:create") + "?day=" + day.isoformat(),
    })
    # Today's actionable suggestions only; historical calendar navigation stays light.
    if ready and salon.is_active and day == timezone.localdate():
        from apps.retention.solo_growth import daily_growth_review
        ctx["solo_daily_growth"] = daily_growth_review(salon=salon, membership=request.membership)
    from apps.appointments.booking import appointment_booking_context, appointment_booking_form
    override = getattr(request, "booking_form_override", None)
    if ready or override is not None:
        form = override if override is not None else appointment_booking_form(request, initial={"appointment_date": day})
        ctx.update(appointment_booking_context(request, form=form, book_modal_open=override is not None or request.GET.get("book") == "1"))
        ctx["solo_booking_available"] = True
    # Team rankings add no value for a single permanent provider.
    ctx["analytics"]["staff_visible"] = False
    return render(request, "dashboard/solo_workspace.html", ctx)
