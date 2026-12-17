"""Solo daily operations, using the existing owner and tenant authorization."""
from datetime import timedelta

import jdatetime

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
    upcoming = list(
        Appointment.scoped(salon)
        .filter(start_at__gte=timezone.now(), status__in=[
            Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN,
        ])
        .select_related("customer", "service")
        .order_by("start_at", "pk")[:3]
    )
    tasks = SpecialistTask.scoped(salon).filter(staff=profile, completed=False, due_date__lte=day).order_by("due_date", "pk")[:5] if profile else []
    ready = bool(profile and profile.is_active and profile.is_bookable and profile.services.filter(salon=salon, is_active=True, is_deleted=False).exists()
                 and profile.work_hours.filter(is_closed=False).exists())
    from apps.finance.models import InvoiceLine
    from apps.packages.models import PackageSessionUse
    from apps.salons.permissions_policy import P_APPOINTMENT_COMPLETE, P_INVENTORY_MANAGE, P_PAYMENT_CREATE, P_PAYMENT_VIEW, has_permission
    invoice_lines = InvoiceLine.scoped(salon).filter(appointment_id=OuterRef("pk"), invoice__salon=salon)
    schedule = appointments.exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]).select_related("customer", "service", "staff").annotate(
        solo_invoice_id=Subquery(invoice_lines.values("invoice_id")[:1]),
        solo_package_used=Exists(PackageSessionUse.objects.filter(appointment_id=OuterRef("pk"))),
    ).order_by("start_at", "pk")[:8]
    week_start = day - timedelta(days=(day.weekday() + 2) % 7)
    week_begin, _ = day_bounds(week_start)
    _, week_end = day_bounds(week_start + timedelta(days=6))
    from django.db.models.functions import TruncDate
    from django.db.models import Count
    counts = dict(Appointment.scoped(salon).filter(start_at__gte=week_begin, start_at__lt=week_end)
                  .exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW])
                  .annotate(local_day=TruncDate("start_at", tzinfo=timezone.get_current_timezone()))
                  .values("local_day").annotate(total=Count("pk")).values_list("local_day", "total"))
    week_days = []
    for offset, label in enumerate(("شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه")):
        date = week_start + timedelta(days=offset)
        week_days.append({"date": date, "label": label, "count": counts.get(date, 0), "selected": date == day, "today": date == timezone.localdate(), "jalali_day": jdatetime.date.fromgregorian(date=date).day})
    ctx.update({
        "solo_week_days": week_days,
        "solo_completed": appointments.filter(status=Appointment.Status.COMPLETED).count(),
        "solo_workspace": True,
        "solo_profile": profile,
        "solo_ready": ready,
        "solo_remaining": active.count(),
        "solo_next": next_appt,
        "solo_upcoming_appointments": upcoming,
        "solo_schedule": schedule,
        "solo_can_complete": has_permission(request.membership, P_APPOINTMENT_COMPLETE),
        "solo_can_record_material": has_permission(request.membership, P_INVENTORY_MANAGE),
        "solo_today": day == timezone.localdate(),
        "solo_can_checkout": has_permission(request.membership, P_PAYMENT_CREATE),
        "solo_can_view_invoice": has_permission(request.membership, P_PAYMENT_VIEW),
        "solo_tasks": tasks,
        "solo_booking_url": reverse("appointments:create") + "?day=" + day.isoformat(),
    })
    from apps.appointments.public_booking import public_booking_profiles
    from apps.salons.models import SalonWorkHours
    from apps.salons.permissions_policy import P_SALON_SETTINGS
    from apps.staff.models import StaffWorkHours
    providers = public_booking_profiles(salon)
    public_services = profile.services.filter(salon=salon, is_active=True, is_public=True, is_deleted=False, duration_minutes__gt=0) if profile else None
    opening = {row.weekday: row for row in SalonWorkHours.objects.filter(salon=salon, is_closed=False)}
    compatible_hours = False
    if profile and public_services is not None:
        minimum = public_services.order_by("duration_minutes").values_list("duration_minutes", flat=True).first()
        if minimum:
            for row in StaffWorkHours.objects.filter(staff=profile, is_closed=False):
                other = opening.get(row.weekday)
                if other:
                    a, b = max(row.start_time, other.start_time), min(row.end_time, other.end_time)
                    minutes = (b.hour*60+b.minute)-(a.hour*60+a.minute)
                    if minutes >= minimum:
                        compatible_hours = True
                        break
    checks = [
        ("پروفایل کاری قابل رزرو", bool(profile and providers.filter(pk=profile.pk).exists() and providers.count() == 1)),
        ("خدمت عمومی فعال", bool(public_services is not None and public_services.exists())),
        ("ساعات کاری هماهنگ", compatible_hours),
        ("شماره تماس عمومی", bool(salon.public_phone.strip())),
        ("پذیرش آنلاین فعال", salon.is_active and salon.is_accepting_bookings),
    ]
    ctx.update({"solo_public_checks": checks, "solo_public_ready": all(ok for _, ok in checks),
                "solo_public_url": request.build_absolute_uri(reverse("salons_public:booking_start", kwargs={"slug":salon.slug})),
                "solo_can_manage_booking": has_permission(request.membership, P_SALON_SETTINGS),
                "solo_pending_online": appointments.filter(source=Appointment.Source.PUBLIC, status=Appointment.Status.PENDING).count()})
    # Today's actionable suggestions only; historical calendar navigation stays light.
    if ready and salon.is_active and day == timezone.localdate():
        from apps.retention.solo_growth import daily_growth_review
        ctx["solo_daily_growth"] = daily_growth_review(salon=salon, membership=request.membership)
    from apps.appointments.booking import appointment_booking_context, appointment_booking_form
    override = getattr(request, "booking_form_override", None)
    if ready or override is not None:
        initial = {"appointment_date": day}
        if override is None and request.GET.get("book") == "1":
            from apps.customers.models import Customer
            from apps.salons.permissions_policy import P_APPOINTMENT_CREATE
            if has_permission(request.membership, P_APPOINTMENT_CREATE):
                def preset_id(key):
                    raw = request.GET.get(key, "")
                    return int(raw) if raw.isascii() and raw.isdecimal() and len(raw) <= 18 else None
                customer = Customer.scoped(salon).filter(pk=preset_id("rebook_customer"), is_deleted=False).first()
                service = profile.services.filter(pk=preset_id("rebook_service"), salon=salon, is_active=True, is_deleted=False).first() if ready else None
                if customer:
                    initial["customer"] = customer
                    if service:
                        initial["service"] = service.pk
        form = override if override is not None else appointment_booking_form(request, initial=initial)
        ctx.update(appointment_booking_context(request, form=form, book_modal_open=override is not None or request.GET.get("book") == "1"))
        ctx["solo_booking_available"] = True
        # Do not persist preselection parameters after submitting the shared form.
        params = request.GET.copy()
        for key in ("book", "rebook_customer", "rebook_service"):
            params.pop(key, None)
        params["day"] = day.isoformat()
        ctx["booking_return_path"] = reverse("dashboard:home") + "?" + params.urlencode()
    if day == timezone.localdate():
        from apps.dashboard.solo_insights_views import solo_insights_context
        ctx["solo_insights_summary"] = solo_insights_context(request)
    # Compact guest-provider access on the solo owner's main workspace.
    from apps.staff.models import GuestProvider, GuestVisit
    today = timezone.localdate()
    guests = GuestProvider.scoped(salon).filter(is_active=True)
    visits = GuestVisit.scoped(salon).filter(cancelled=False, guest__is_active=True)
    from apps.staff.guest_forms import GuestForm
    ctx["solo_guest_form"] = GuestForm(salon=salon)
    ctx["solo_guest_summary"] = {
        "active": guests.count(),
        "today": visits.filter(day=today, guest__in=guests).values("guest_id").distinct().count(),
        "upcoming": visits.filter(day__gte=today, guest__in=guests).count(),
        "recent": list(guests.order_by("-created_at")[:3]),
    }
    # Team rankings add no value for a single permanent provider.
    ctx["analytics"]["staff_visible"] = False
    return render(request, "dashboard/solo_workspace.html", ctx)
