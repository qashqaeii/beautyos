from datetime import date, timedelta

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.core.utils.dates import jalali_month_bounds, today_jalali_label, to_jalali
from apps.dashboard.analytics import overview_analytics
from apps.dashboard.nav import (
    can_see_calendar,
    can_see_management,
    can_see_overview,
    can_see_reception,
    can_see_specialists,
)
from apps.dashboard.role_services import day_bounds, get_overview_context, parse_dashboard_day
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions import role_at_least
from apps.salons.permissions_policy import P_STAFF_MANAGE, has_permission
from apps.staff.models import StaffProfile, StaffWorkHours


def _finance_range(day, range_key: str):
    day_start, day_end = day_bounds(day)
    if range_key == "week":
        pay_start = day_start - timedelta(days=6)
        return pay_start, day_end
    if range_key == "month":
        pay_start, _ = day_bounds(jalali_month_bounds(day)[0])
        return pay_start, day_end
    return day_start, day_end


@salon_required
def home(request):
    membership = request.membership
    if not membership:
        return redirect("salons_onboarding:create")

    if membership.role == SalonMembership.Role.SUPPORT:
        from apps.dashboard.support_workspace import support_workspace
        return support_workspace(request)

    if membership.role == SalonMembership.Role.RECEPTIONIST:
        from apps.dashboard.receptionist_workspace import render_receptionist_workspace
        return render_receptionist_workspace(request)

    if not can_see_overview(membership):
        if membership.role == SalonMembership.Role.SPECIALIST:
            return redirect("dashboard:specialist_workspace")
        if can_see_calendar(membership):
            url = reverse("appointments:calendar")
            profile = getattr(membership, "staff_profile", None)
            if profile:
                return redirect(f"{url}?staff={profile.pk}")
            return redirect(url)
        raise PermissionDenied

    day = parse_dashboard_day(request)
    # Bound the overview to dates that can safely be converted to Jalali
    # and expanded into adjacent days and a 30-day reporting window.
    if not date(1900, 1, 1) <= day <= date(2200, 12, 31):
        day = timezone.localdate()
    range_key = request.GET.get("range", "day")
    if range_key not in {"day", "week", "month"}:
        range_key = "day"
    trend_days = 30 if request.GET.get("trend") == "30" else 7
    pay_start, pay_end = _finance_range(day, range_key)
    ctx = get_overview_context(request.salon, membership, day, pay_start, pay_end)
    ctx["analytics"] = overview_analytics(request.salon, membership, day, trend_days)
    ctx.update(
        {
            "today_jalali": today_jalali_label(),
            "day_jalali": to_jalali(day),
            "salon": request.salon,
            "membership": membership,
            "range_key": range_key,
            "finance_period_label": {"day": "روز انتخاب‌شده", "week": "۷ روز منتهی به تاریخ انتخابی", "month": "از ابتدای ماه شمسی تا تاریخ انتخابی"}[range_key],
            "trend_days": trend_days,
            "today_iso": timezone.localdate().isoformat(),
            "prev_day": (day - timedelta(days=1)).isoformat(),
            "next_day": (day + timedelta(days=1)).isoformat(),
            "show_finance": ctx["finance"] is not None,
        }
    )
    from apps.salons.entitlements import entitlements_for
    if membership.role == SalonMembership.Role.OWNER and entitlements_for(request.salon).is_solo:
        from apps.dashboard.solo_workspace import render_solo_workspace
        return render_solo_workspace(request, ctx)
    return render(request, "dashboard/overview.html", ctx)


@salon_required
def management(request):
    membership = request.membership
    if not can_see_management(membership):
        raise PermissionDenied
    from apps.salons.permissions_policy import (
        P_COMMISSION_MANAGE,
        P_CUSTOMER_VIEW, P_CUSTOMER_CREATE, P_CUSTOMER_UPDATE, P_APPOINTMENT_VIEW,
        P_EXPENSE_MANAGE,
        P_FINANCE_REPORTS,
        P_INVENTORY_MANAGE,
        P_LOYALTY_MANAGE,
        P_MEMBERS_MANAGE,
        P_SALON_SETTINGS,
        P_STAFF_MANAGE,
    )

    links = [{"title": "درخواست‌های کارکنان", "url": reverse("dashboard:specialist_requests_review"), "icon": "clipboard-check"}]
    if has_permission(membership, P_STAFF_MANAGE):
        links.append({"title": "کارکنان و متخصص‌ها", "url": reverse("staff:list"), "icon": "user-round"})
    if has_permission(membership, P_CUSTOMER_VIEW):
        links.append({"title": "مشتریان", "url": reverse("customers:list"), "icon": "users"})
    if has_permission(membership, P_APPOINTMENT_VIEW):
        links.append({"title": "وظایف و تحویل شیفت", "url": reverse("dashboard:reception_operations"), "icon": "clipboard-list"})
    if all(has_permission(membership, p) for p in (P_CUSTOMER_VIEW, P_CUSTOMER_CREATE, P_CUSTOMER_UPDATE)):
        links.append({"title": "جذب و پیگیری مشتریان", "url": reverse("dashboard:reception_leads"), "icon": "inbox"})
    can_manage_catalog = role_at_least(membership, SalonMembership.Role.MANAGER)
    if can_manage_catalog:
        links.append({"title": "مدیریت عروس", "url": reverse("dashboard:bridal"), "icon": "heart"})
        links.append({"title": "خدمات", "url": reverse("services:list"), "icon": "scissors"})
    if has_permission(membership, P_FINANCE_REPORTS):
        links.append({"title": "درآمد و پرداخت‌ها", "url": reverse("finance:overview"), "icon": "wallet"})
    if has_permission(membership, P_EXPENSE_MANAGE):
        links.append({"title": "هزینه‌ها", "url": reverse("expenses:overview"), "icon": "receipt"})
    if has_permission(membership, P_COMMISSION_MANAGE):
        links.append({"title": "پورسانت", "url": reverse("commissions:overview"), "icon": "percent"})
    if has_permission(membership, P_INVENTORY_MANAGE):
        links.append({"title": "محصولات و موجودی", "url": reverse("inventory:list"), "icon": "boxes"})
    if has_permission(membership, P_LOYALTY_MANAGE):
        links.append({"title": "باشگاه مشتریان", "url": reverse("loyalty:overview"), "icon": "gem"})
    if has_permission(membership, P_MEMBERS_MANAGE):
        links.append({"title": "اعضا و دعوت", "url": reverse("salons_members:home"), "icon": "user-plus"})
    if has_permission(membership, P_SALON_SETTINGS):
        links.append({"title": "اطلاعات سالن", "url": reverse("salons_settings:home"), "icon": "building-2"})
    if can_manage_catalog:
        links.append({"title": "نمونه‌کارها", "url": reverse("portfolio:list"), "icon": "images"})
    from apps.salons.entitlements import entitlements_for
    solo = membership.role == SalonMembership.Role.OWNER and entitlements_for(request.salon).is_solo
    if solo:
        links = [link for link in links if link["icon"] not in {"clipboard-check", "clipboard-list", "percent", "user-plus"}]
        for link in links:
            if link["icon"] == "user-round":
                link["title"] = "پروفایل و ساعات کاری من"
            elif link["icon"] == "building-2":
                link["title"] = "اطلاعات کسب‌وکار"
    if not solo and membership.role in (SalonMembership.Role.OWNER, SalonMembership.Role.MANAGER):
        links.append({"title":"نیروهای خدماتی","url":reverse("dashboard:support_directory"),"icon":"hand-helping"})
    descriptions = {
        "clipboard-check": "بررسی درخواست‌های مرخصی، شیفت و تسویه",
        "clipboard-list": "وظایف تیم و گزارش تحویل شیفت",
        "hand-helping": "مدیریت نیروهای خدماتی سالن",
        "inbox": "درخواست‌های مشتریان و نرخ تبدیل",
        "user-round": "پروفایل، ساعات کاری و دسترسی تیم",
        "users": "پرونده، سوابق و ارتباط با مشتریان",
        "scissors": "تعرفه، مدت و دسته‌بندی خدمات",
        "heart": "پرونده عروس، تقویم مراسم و پکیج‌های اختصاصی",
        "wallet": "دریافتی، بدهی و تسویه متخصصان",
        "receipt": "ثبت و مرور هزینه‌های سالن",
        "percent": "قوانین و محاسبه سهم متخصصان",
        "boxes": "موجودی، دسته‌بندی و گردش کالا",
        "gem": "امتیازها و سطح وفاداری مشتریان",
        "user-plus": "عضویت و دعوت همکاران",
        "building-2": "هویت سالن و تنظیمات صفحه عمومی",
        "images": "مدیریت گالری و تصاویر خدمات",
    }
    for link in links:
        link["description"] = descriptions.get(link["icon"], "")
        if solo and link["icon"] == "user-round":
            link["description"] = "پروفایل شخصی، خدمات و برنامه کاری"
        if solo and link["icon"] == "wallet":
            link["description"] = "دریافتی و مانده مطالبات کسب‌وکار"
    group_specs = (
        ("مدیریت افراد", "users-round", ("user-round", "users", "user-plus", "clipboard-check", "clipboard-list", "hand-helping")),
        ("مدیریت مالی", "wallet", ("wallet", "receipt", "percent")),
        ("خدمات و عملیات", "briefcase-business", ("scissors", "heart", "boxes")),
        ("توسعه و برندینگ", "sparkles", ("gem", "images", "building-2", "inbox")),
    )
    by_icon = {link["icon"]: link for link in links}
    groups = []
    for title, icon, keys in group_specs:
        items = [by_icon[key] for key in keys if key in by_icon]
        if items:
            groups.append({"title": title, "icon": icon, "items": items})
    return render(
        request,
        "dashboard/management.html",
        {"links": links, "management_groups": groups, "management_columns": [column for column in (groups[::2], groups[1::2]) if column], "membership": membership},
    )


@salon_required
def specialists(request):
    membership = request.membership
    if membership and membership.role == SalonMembership.Role.SPECIALIST:
        return redirect("dashboard:specialist_workspace")
    if not can_see_specialists(membership):
        raise PermissionDenied

    from datetime import date

    from apps.appointments.booking import appointment_booking_context
    from apps.core.utils.dates import week_start_saturday
    from apps.dashboard.specialist_list import build_specialist_rows
    from apps.salons.permissions_policy import P_APPOINTMENT_CREATE, has_permission

    week_start = week_start_saturday(timezone.localdate())
    profiles = list(
        StaffProfile.scoped(request.salon)
        .filter(is_deleted=False, is_active=True, membership__is_active=True, membership__salon=request.salon, membership__role__in=[SalonMembership.Role.SPECIALIST, SalonMembership.Role.OWNER])
        .exclude(membership__role=SalonMembership.Role.OWNER, is_bookable=False)
        .select_related("membership__user")
        .prefetch_related("services", "work_hours", "time_off")
        .order_by("display_name")
    )
    staff_rows = build_specialist_rows(profiles, week_start=week_start)
    if role_at_least(membership, SalonMembership.Role.MANAGER) and request.GET.get("book") != "1" and profiles:
        selected = next((p for p in profiles if str(p.pk) == request.GET.get("staff")), profiles[0])
        return _render_specialist_workspace(request, selected, team_profiles=profiles)
    can_book_appointment = has_permission(membership, P_APPOINTMENT_CREATE)

    query = request.GET.get("q", "").strip()[:100]
    service_filter = request.GET.get("service", "")
    state = request.GET.get("state", "")
    options = {str(s.pk): s for row in staff_rows for s in row["services"]}
    if service_filter not in options:
        service_filter = ""
    counts = {key: sum(row["status_key"] == key for row in staff_rows) for key in ("free", "busy", "off", "leave")}
    total = len(staff_rows)
    if query:
        staff_rows = [row for row in staff_rows if query.casefold() in row["profile"].full_display_name.casefold()]
    if service_filter:
        staff_rows = [row for row in staff_rows if any(str(s.pk) == service_filter for s in row["services"])]
    if state in ("free", "busy", "off", "leave"):
        staff_rows = [row for row in staff_rows if row["status_key"] == state]
    elif state == "available":
        staff_rows = [row for row in staff_rows if row["next_slot"]]
    else:
        state = ""
    ctx = {
        "directory_total": total, "directory_counts": counts, "directory_query": query,
        "directory_services": sorted(options.values(), key=lambda s: s.name),
        "directory_service": int(service_filter) if service_filter else None,
        "directory_state": state, "directory_view": "cards" if request.GET.get("view") == "cards" else "list",
        "directory_modes": [{"key": "list", "label": "فهرست", "icon": "list"}, {"key": "cards", "label": "کارتی", "icon": "layout-grid"}],
        "staff_rows": staff_rows,
        "staff_count": len(staff_rows),
        "can_manage_staff": has_permission(membership, P_STAFF_MANAGE),
        "can_book_appointment": can_book_appointment,
        "book_modal_open": False,
    }
    if can_book_appointment and request.GET.get("book") == "1":
        ctx.update(appointment_booking_context(request, book_modal_open=True))
    return render(request, "dashboard/specialists.html", ctx)


@salon_required
def specialist_workspace(request):
    """Private specialist workspace: never accept a staff id from the client."""
    from django.db.models import Sum
    from apps.salons.permissions_policy import P_APPOINTMENT_CREATE, has_permission
    from apps.appointments.models import Appointment
    from apps.commissions.models import CommissionEntry
    from apps.dashboard.role_services import day_bounds
    from apps.staff.models import StaffWorkHours
    from apps.core.utils.dates import jalali_month_bounds

    membership = request.membership
    if not membership or membership.role != SalonMembership.Role.SPECIALIST or not membership.is_active:
        raise PermissionDenied
    profile = StaffProfile.scoped(request.salon).filter(
        membership=membership, is_active=True, is_deleted=False
    ).first()
    if profile is None:
        raise PermissionDenied

    return _render_specialist_workspace(request, profile)


@salon_required
def specialist_section(request, section):
    """Personal sections; the membership determines ownership."""
    from django.http import Http404
    from django.core.paginator import Paginator
    from apps.appointments.models import Appointment
    from apps.commissions.models import CommissionEntry, CommissionSettlement
    from apps.staff.models import StaffTimeOff, SpecialistTask
    from django.db.models import Count, Max, Sum, Q
    membership = request.membership
    if not membership or not membership.is_active or membership.role != SalonMembership.Role.SPECIALIST:
        raise PermissionDenied
    profile = StaffProfile.scoped(request.salon).filter(
        membership=membership, is_active=True, is_deleted=False
    ).first()
    if profile is None:
        raise PermissionDenied
    if section == "collaboration-finance":
        from apps.dashboard.specialist_collaboration_finance import render_collaboration_finance
        return render_collaboration_finance(request, profile)
    if section == "personal-finance":
        from apps.dashboard.specialist_finance import render_finance
        return render_finance(request, profile)
    if section in {"personal-customers", "personal-services"}:
        from apps.dashboard.specialist_directory import render_directory
        return render_directory(request, profile, section)
    if section == "calendar":
        from apps.dashboard.specialist_calendar import render_calendar
        return render_calendar(request, profile)
    if section == "locations":
        from apps.dashboard.specialist_locations import render_locations
        return render_locations(request, profile)
    titles = {
        "appointments": "نوبت‌های من", "customers": "مشتریان من",
        "services": "خدمات من", "hours": "ساعات کاری و مرخصی",
        "finance": "درآمد و پورسانت من", "performance": "عملکرد من",
        "tasks": "وظایف و یادآوری‌ها",
    }
    if section not in titles:
        raise Http404
    own = Appointment.scoped(request.salon).filter(staff=profile)
    ctx = {"profile": profile, "section": section, "section_title": titles[section]}
    if request.method == "POST" and section != "tasks":
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(["GET"])
    if section == "tasks":
        from apps.dashboard.specialist_tasks import render_tasks
        return render_tasks(request, profile)
    if section == "appointments":
        from apps.dashboard.personal_appointments import render_appointments
        return render_appointments(request, profile, own)
    elif section == "customers":
        from apps.dashboard.personal_customers import render_customers
        return render_customers(request, profile, own)
    elif section == "services":
        from apps.dashboard.personal_services import render_services
        return render_services(request, profile, own)
    elif section == "hours":
        from apps.dashboard.personal_hours import render_hours
        return render_hours(request, profile)
    elif section == "finance":
        from apps.dashboard.personal_finance import render_finance
        return render_finance(request, profile)
    else:
        return _render_specialist_workspace(request, profile)
    ctx["page"] = Paginator(rows, 25).get_page(request.GET.get("page"))
    return render(request, "dashboard/specialist_section.html", ctx)


def _render_specialist_workspace(request, profile, *, team_profiles=None):
    from django.db.models import Sum, Count, Q
    from django.db.models.functions import TruncDate
    from apps.staff.models import StaffTimeOff, SpecialistTask
    from apps.appointments.models import Appointment
    from apps.commissions.models import CommissionEntry
    from apps.salons.permissions_policy import P_APPOINTMENT_CREATE, P_FINANCE_REPORTS
    membership = request.membership
    today = timezone.localdate()
    start, end = day_bounds(today)
    now = timezone.now()
    own_appts = Appointment.scoped(request.salon).filter(staff=profile)
    active = own_appts.exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW])
    today_appts = active.filter(start_at__gte=start, start_at__lt=end).select_related(
        "customer", "service"
    ).order_by("start_at")
    upcoming = active.filter(start_at__gte=now).exclude(status=Appointment.Status.COMPLETED).select_related("customer", "service").order_by("start_at", "pk")
    period = request.GET.get("period", "month")
    if period not in {"week", "month"}:
        period = "month"
    month_start, month_end = jalali_month_bounds(today)
    if period == "week":
        month_start, month_end = today - timedelta(days=6), today
    month_start_dt, _ = day_bounds(month_start)
    _, month_end_dt = day_bounds(month_end)
    month_appts = active.filter(start_at__gte=month_start_dt, start_at__lt=month_end_dt)
    completed_month = month_appts.filter(status=Appointment.Status.COMPLETED)
    weekday = (today.weekday() + 2) % 7
    hours = StaffWorkHours.scoped(request.salon).filter(staff=profile, weekday=weekday).first()

    leave_today = StaffTimeOff.scoped(request.salon).filter(staff=profile, start_date__lte=today, end_date__gte=today, start_time__isnull=True).exists()
    finance_visible = team_profiles is None or has_permission(membership, P_FINANCE_REPORTS)
    entries = CommissionEntry.scoped(request.salon).filter(
        staff=profile, created_at__gte=month_start_dt, created_at__lt=month_end_dt
    ).exclude(status=CommissionEntry.Status.VOID)
    amounts = entries.aggregate(earned=Sum("commission_amount_toman"), settled=Sum("settled_amount_toman")) if finance_visible else {}
    earned = int(amounts.get("earned") or 0)
    settled = int(amounts.get("settled") or 0)
    daily = dict(month_appts.annotate(day=TruncDate("start_at", tzinfo=timezone.get_current_timezone())).values("day").annotate(total=Count("pk")).values_list("day", "total"))
    chart_buckets = []
    cursor = month_start
    step = 1 if period == "week" else 7
    while cursor <= month_end:
        bucket_end = min(cursor + timedelta(days=step - 1), month_end)
        count = sum(daily.get(cursor + timedelta(days=i), 0) for i in range((bucket_end - cursor).days + 1))
        chart_buckets.append({"label": str(to_jalali(cursor)), "count": count})
        cursor = bucket_end + timedelta(days=1)
    max_count = max((item["count"] for item in chart_buckets), default=0) or 1
    for index, item in enumerate(chart_buckets):
        item["x"] = 24 + round(index * 272 / max(len(chart_buckets) - 1, 1))
        item["y"] = 65 - round(item["count"] * 45 / max_count)
    chart_line = " ".join(f'{item["x"]},{item["y"]}' for item in chart_buckets)
    chart_area = f"24,65 {chart_line} {chart_buckets[-1]['x']},65" if chart_buckets else ""
    today_stats = today_appts.aggregate(total=Count("pk"), completed=Count("pk", filter=Q(status=Appointment.Status.COMPLETED)))
    period_stats = month_appts.aggregate(total=Count("pk"), completed=Count("pk", filter=Q(status=Appointment.Status.COMPLETED)), customers=Count("customer_id", distinct=True))
    next_appt = upcoming.first()
    due_tasks = SpecialistTask.scoped(request.salon).filter(staff=profile, completed=False, due_date__lte=today).count() if team_profiles is None else 0
    global_overview = None
    if team_profiles is None and membership.role == SalonMembership.Role.SPECIALIST and profile.membership_id == membership.pk:
        from apps.dashboard.specialist_overview import build_overview
        global_overview = build_overview(request.user, profile, start, end, request.GET.get("location", ""))
    return render(request, "dashboard/specialist_workspace.html", {
        "global_overview": global_overview,
        "profile": profile,
        "team_profiles": team_profiles,
        "chart_buckets": chart_buckets,
        "can_book_appointment": has_permission(membership, P_APPOINTMENT_CREATE),
        "today_jalali": to_jalali(today),
        "today_appointments": today_appts[:3],
        "today_count": today_stats["total"],
        "today_completed": today_stats["completed"],
        "today_remaining": today_stats["total"] - today_stats["completed"],
        "next_appointment": next_appt,
        "month_count": period_stats["total"],
        "month_completed": period_stats["completed"],
        "month_customers": period_stats["customers"],
        "chart_line": chart_line,
        "chart_area": chart_area,
        "period": period,
        "period_label": "۷ روز اخیر" if period == "week" else "ماه جاری",
        "leave_today": leave_today,
        "due_tasks": due_tasks,
        "hours": hours,
        "finance_visible": finance_visible,
        "earned": earned if finance_visible else None,
        "settled": settled if finance_visible else None,
        "outstanding": max(earned - settled, 0) if finance_visible else None,
    })


@salon_required
def specialist_requests(request):
    from apps.staff.models import SpecialistRequest
    from apps.staff.request_forms import SpecialistRequestForm
    from django.core.paginator import Paginator
    from django.contrib import messages
    from django.http import HttpResponseBadRequest, HttpResponseNotAllowed
    membership = request.membership
    if not membership or not membership.is_active or membership.role != SalonMembership.Role.SPECIALIST:
        raise PermissionDenied
    profile = StaffProfile.scoped(request.salon).filter(membership=membership, is_active=True, is_deleted=False).first()
    if profile is None:
        raise PermissionDenied
    rows = SpecialistRequest.scoped(request.salon).filter(staff=profile)
    initial_kind = request.GET.get("kind", "")
    modal_open = request.GET.get("modal") == "create" or initial_kind in SpecialistRequest.Kind.values
    form = SpecialistRequestForm(initial={"kind": initial_kind} if initial_kind in SpecialistRequest.Kind.values else {})
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            modal_open = True
            form = SpecialistRequestForm(request.POST)
            if form.is_valid():
                SpecialistRequest.objects.create(salon=request.salon, staff=profile, **form.cleaned_data)
                messages.success(request, "درخواست برای بررسی مدیر ثبت شد.")
                return redirect("dashboard:specialist_requests")
        elif action == "withdraw":
            pk = request.POST.get("request_id", "")
            if not pk.isascii() or not pk.isdigit() or len(pk) > 18:
                return HttpResponseBadRequest()
            changed = rows.filter(pk=int(pk), status=SpecialistRequest.Status.PENDING).update(
                status=SpecialistRequest.Status.WITHDRAWN, updated_at=timezone.now())
            if not changed:
                return HttpResponseBadRequest("درخواست قابل تغییر نیست.")
            return redirect("dashboard:specialist_requests")
        else:
            return HttpResponseBadRequest()
    elif request.method != "GET":
        return HttpResponseNotAllowed(["GET", "POST"])
    return render(request, "dashboard/specialist_requests.html", {
        "form": form, "page": Paginator(rows, 20).get_page(request.GET.get("page")), "review_mode": False, "modal_open": modal_open,
    })


@salon_required
def specialist_requests_review(request):
    from apps.dashboard.employee_requests import review_workspace
    if not can_see_management(request.membership):
        raise PermissionDenied
    return review_workspace(request)
