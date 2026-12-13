"""Solo daily operations, using the existing owner and tenant authorization."""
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
    ctx.update({
        "solo_workspace": True,
        "solo_profile": profile,
        "solo_ready": ready,
        "solo_remaining": active.count(),
        "solo_next": next_appt,
        "solo_schedule": appointments.exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]).select_related("customer", "service", "staff").order_by("start_at", "pk")[:8],
        "solo_tasks": tasks,
        "solo_booking_url": reverse("appointments:create") + "?day=" + day.isoformat(),
    })
    # Team rankings add no value for a single permanent provider.
    ctx["analytics"]["staff_visible"] = False
    return render(request, "dashboard/solo_workspace.html", ctx)
