"""Personal customer directory and history; no cross-specialist access."""
from urllib.parse import urlencode
from django.core.paginator import Paginator
from django.db.models import Count, Max, Min, Q
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.core.utils.dates import jalali_month_bounds
from apps.dashboard.role_services import day_bounds
from apps.dashboard.personal_appointments import _positive_id


def render_customers(request, profile, own):
    own = own.filter(customer__salon=request.salon, customer__is_deleted=False,
                     service__salon=request.salon)
    eligible = own.exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW])
    completed = Q(status=Appointment.Status.COMPLETED)
    rows = eligible.order_by().values("customer_id", "customer__full_name").annotate(
        visits=Count("pk", filter=completed),
        first_visit=Min("start_at", filter=completed),
        last_visit=Max("start_at", filter=completed),
        last_booking=Max("start_at"),
    )
    today = timezone.localdate()
    month_start, _ = jalali_month_bounds(today)
    start, _ = day_bounds(month_start)
    _, end = day_bounds(today)
    new = Q(first_visit__gte=start, first_visit__lt=end)
    stats = {"total": rows.count(), "new": rows.filter(new).count(),
             "returning": rows.filter(visits__gte=2).count(), "unserved": rows.filter(visits=0).count()}
    q = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status", "")
    sort = request.GET.get("sort", "recent")
    choices = {"new": new, "returning": Q(visits__gte=2), "unserved": Q(visits=0), "served": Q(visits__gt=0)}
    if q:
        rows = rows.filter(customer__full_name__icontains=q)
    if status in choices:
        rows = rows.filter(choices[status])
    else:
        status = ""
    orders = {"recent": ("-last_booking", "customer_id"), "name": ("customer__full_name", "customer_id"),
              "visits": ("-visits", "customer_id")}
    if sort not in orders:
        sort = "recent"
    page = Paginator(rows.order_by(*orders[sort]), 6).get_page(request.GET.get("page"))
    params = {k: val for k, val in dict(q=q, status=status, sort=sort).items() if val}
    query = urlencode(params)
    base = reverse("dashboard:specialist_section", kwargs={"section": "customers"})
    close_url = base + "?" + urlencode({**params, "page": page.number})
    history_customer = None
    history_page = None
    if "history" in request.GET:
        customer_id = _positive_id(request.GET.get("history", ""))
        if not customer_id:
            raise Http404
        history_customer = eligible.filter(customer_id=customer_id).order_by().values(
            "customer_id", "customer__full_name").annotate(
                visits=Count("pk", filter=completed), last_booking=Max("start_at")).order_by("customer_id").first()
        if history_customer is None:
            raise Http404
        history_page = Paginator(own.filter(customer_id=customer_id).select_related("service")
                                 .order_by("-start_at", "-pk"), 8).get_page(request.GET.get("history_page"))
    return render(request, "dashboard/specialist_customers.html", {
        "profile": profile, "stats": stats, "page": page, "q": q, "status_filter": status,
        "sort": sort, "query": query, "close_url": close_url,
        "history_customer": history_customer, "history_page": history_page,
        "statuses": [("", "همه مشتریان"), ("new", "جدید ماه"), ("returning", "مراجعه تکراری"),
                     ("unserved", "بدون خدمت تکمیل‌شده"), ("served", "دارای سابقه")],
    })
