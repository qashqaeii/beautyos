"""Read-only appointment directory, scoped to the authenticated specialist."""
from datetime import timedelta
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.dashboard.role_services import day_bounds


def _positive_id(raw):
    return int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 18 and int(raw) > 0 else None


def render_appointments(request, profile, own):
    filters = request.GET
    own = own.filter(customer__salon=request.salon, service__salon=request.salon)
    rows = own.select_related("customer", "service")
    q = filters.get("q", "").strip()[:100]
    period = filters.get("period", "all")
    if period not in {"all", "today", "tomorrow", "week"}:
        period = "all"
    today = timezone.localdate()
    if period != "all":
        first = today + timedelta(days=1) if period == "tomorrow" else today
        if period == "week":
            first = today - timedelta(days=(today.weekday()+2)%7)
        last = first + timedelta(days=6) if period == "week" else first
        start, _ = day_bounds(first)
        _, end = day_bounds(last)
        rows = rows.filter(start_at__gte=start, start_at__lt=end)
    customer = _positive_id(filters.get("customer", ""))
    service = _positive_id(filters.get("service", ""))
    if customer:
        rows = rows.filter(customer_id=customer)
    if q:
        rows = rows.filter(customer__full_name__icontains=q)
    if service:
        rows = rows.filter(service_id=service)
    stats = rows.aggregate(total=Count("pk"),
        confirmed=Count("pk", filter=Q(status=Appointment.Status.CONFIRMED)),
        pending=Count("pk", filter=Q(status=Appointment.Status.PENDING)),
        completed=Count("pk", filter=Q(status=Appointment.Status.COMPLETED)))
    status = filters.get("status", "")
    if status not in Appointment.Status.values:
        status = ""
    if status:
        rows = rows.filter(status=status)
    sort = "oldest" if filters.get("sort") == "oldest" else "newest"
    rows = rows.order_by("start_at", "pk") if sort == "oldest" else rows.order_by("-start_at", "-pk")
    page = Paginator(rows, 6).get_page(filters.get("page"))
    from urllib.parse import urlencode
    query = urlencode({k: val for k, val in dict(q=q, period=period, customer=customer,
        service=service, status=status, sort=sort).items() if val})
    services = own.order_by("service__name", "service_id").values_list("service_id", "service__name").distinct()
    context = {
        "profile": profile, "page": page, "stats": stats, "q": q, "period": period,
        "customer_filter": customer, "service_filter": service, "status_filter": status,
        "sort": sort, "services": services, "statuses": Appointment.Status.choices, "query": query,
        "periods": [("all","همه نوبت‌ها"),("today","امروز"),("tomorrow","فردا"),("week","هفته جاری")],
    }
    from apps.salons.permissions_policy import P_APPOINTMENT_CREATE, has_permission
    can_book = profile.is_bookable and has_permission(request.membership, P_APPOINTMENT_CREATE)
    context["can_book_appointment"] = can_book
    override = getattr(request, "booking_form_override", None)
    if can_book and (filters.get("book") == "1" or override is not None):
        from apps.appointments.booking import appointment_booking_context, appointment_booking_form
        from django.urls import reverse
        form = override if override is not None else appointment_booking_form(request, locked_staff=profile)
        context.update(appointment_booking_context(request, form=form, book_modal_open=True))
        context["booking_return_path"] = reverse("dashboard:specialist_section", kwargs={"section":"appointments"})
    return render(request, "dashboard/specialist_appointments.html", context)
