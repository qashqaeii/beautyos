"""Read-only service catalogue for an authenticated specialist."""
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.core.utils.dates import jalali_month_bounds
from apps.dashboard.personal_appointments import _positive_id
from apps.dashboard.role_services import day_bounds
from apps.services.models import Service, ServiceCategory
from apps.staff.models import SpecialistRequest


def render_services(request, profile, own):
    assigned = profile.services.filter(salon=request.salon, is_deleted=False, is_active=True)
    assigned_ids = assigned.order_by().values("pk")
    own = own.filter(service__salon=request.salon)
    completed = own.filter(status=Appointment.Status.COMPLETED)
    today = timezone.localdate()
    month_start, _ = jalali_month_bounds(today)
    start, _ = day_bounds(month_start)
    _, end = day_bounds(today)
    month = completed.filter(start_at__gte=start, start_at__lt=end)
    monthly_counts = dict(month.order_by().values("service_id").annotate(n=Count("pk")).values_list("service_id", "n"))
    categories = ServiceCategory.scoped(request.salon).filter(
        is_deleted=False, is_active=True, pk__in=assigned.values("category_id")
    ).order_by("sort_order", "name")
    stats = {
        "active": assigned.count(),
        "categories": categories.count(),
        "completed_month": sum(monthly_counts.values()),
        "pending": SpecialistRequest.scoped(request.salon).filter(
            staff=profile, kind=SpecialistRequest.Kind.SERVICE,
            status=SpecialistRequest.Status.PENDING).count(),
    }
    # Historical appointments never confer a current service assignment.
    historical = completed.exclude(service_id__in=assigned_ids).order_by().values(
        "service_id", "service__name").annotate(total=Count("pk")).order_by("-total", "service_id")
    history_page = Paginator(historical, 6).get_page(request.GET.get("history_page"))
    q = request.GET.get("q", "").strip()[:100]
    category = _positive_id(request.GET.get("category", ""))
    rows = assigned.select_related("category")
    if q:
        rows = rows.filter(name__icontains=q)
    if category:
        rows = rows.filter(category_id=category, category__salon=request.salon, category__is_deleted=False, category__is_active=True)
    page = Paginator(rows.order_by("name", "pk"), 6).get_page(request.GET.get("page"))
    cards = []
    for service in page:
        cat = service.category
        cards.append({"service": service,
                      "category_name": cat.name if cat and cat.salon_id == request.salon.pk and cat.is_active and not cat.is_deleted else "بدون دسته‌بندی",
                      "monthly_count": monthly_counts.get(service.pk, 0)})
    query = urlencode({k: val for k, val in {"q": q, "category": category}.items() if val})
    return render(request, "dashboard/specialist_services.html", {
        "profile": profile, "stats": stats, "cards": cards, "page": page,
        "categories": categories, "category_filter": category, "q": q,
        "query": query, "history_page": history_page,
    })
