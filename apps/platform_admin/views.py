"""Private platform control center: no salon middleware context is required for operators.

No salon/customer data is written from the overview, lists or reporting pages.
Sensitive mutations are POST-only, CSRF protected and audited.
"""
from datetime import datetime, time, timedelta

import jdatetime
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum, Exists, OuterRef, Subquery, F
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.audit.models import AuditLog
from apps.customers.models import Customer
from apps.expenses.models import Expense
from apps.finance.models import Payment
from apps.platform_admin.forms import ArticleForm, MessageForm, TicketForm
from apps.platform_admin.command_center import command_center_snapshot
from apps.platform_admin.followups import followup_queue
from apps.platform_admin.product_performance import product_performance, salon_product_performance, salon_feature_adoption
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SupportMessage, SupportTicket, SalonSubscription, PlatformActivityEvent
from apps.salons.decorators import salon_required
from apps.salons.models import Salon, SalonMembership
from apps.salons.permissions_policy import P_SALON_SETTINGS, require_permission
from apps.services.models import Service
from apps.staff.models import StaffProfile
from apps.website.models import BlogPost, ContactInquiry


def _last_days(request, default=30):
    try:
        value = int(request.GET.get("days", default))
    except (TypeError, ValueError):
        value = default
    return value if value in (7, 30, 90) else default


def _page(request, queryset, size=20):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def _audit(request, action, entity_type, entity_id, message, salon=None):
    AuditLog.objects.create(
        actor=request.user, salon=salon, action=action,
        entity_type=entity_type, entity_id=str(entity_id),
        message=message, metadata={"scope": "platform"},
        ip_address=request.META.get("REMOTE_ADDR") or None,
    )


def _stats(days):
    now = timezone.now()
    since = now - timedelta(days=days)
    receipts = (
        Payment.objects.filter(created_at__gte=since, paid_amount_toman__gt=0)
        .exclude(status=Payment.Status.REFUNDED)
        .aggregate(total=Sum("paid_amount_toman"))
    )["total"] or 0
    return {
        "salons_total": Salon.objects.count(),
        "salons_active": Salon.objects.filter(is_active=True).count(),
        "salons_recent": Salon.objects.filter(created_at__gte=since).count(),
        "salons_pending_setup": Salon.objects.filter(settings__onboarding_completed_at__isnull=True).count(),
        "users_total": User.objects.count(),
        "users_recent": User.objects.filter(created_at__gte=since).count(),
        "bookings_count": Appointment.objects.filter(created_at__gte=since).count(),
        "bookings_public": Appointment.objects.filter(
            created_at__gte=since, source=Appointment.Source.PUBLIC
        ).count(),
        "appointments_completed": Appointment.objects.filter(
            created_at__gte=since, status=Appointment.Status.COMPLETED
        ).count(),
        "salon_receipts_toman": int(receipts),
        "tickets_open": SupportTicket.objects.filter(
            status__in=[SupportTicket.Status.OPEN, SupportTicket.Status.IN_PROGRESS]
        ).count(),
        "posts_published": BlogPost.published_qs().count(),
    }


def _owner_name(salon):
    membership = (
        SalonMembership.objects.filter(salon=salon, role=SalonMembership.Role.OWNER, is_active=True)
        .select_related("user").order_by("created_at").first()
    )
    return membership.user if membership else None


def _executive_overview(days):
    """Read-only business metrics; platform receipts are separate from salon payments."""
    from apps.platform_admin.saas_finance import finance_metrics
    from apps.platform_admin.growth_dashboard import growth_metrics
    from apps.platform_admin.models import SalesLead, PlatformSubscriptionOrder

    now = timezone.now()
    start = now - timedelta(days=days)
    finance = finance_metrics(days=days, now=now)
    growth = growth_metrics(days=days, now=now)
    registered = Salon.objects.filter(created_at__gte=start, created_at__lt=now)
    previous = Salon.objects.filter(
        created_at__gte=start - timedelta(days=days), created_at__lt=start,
    ).count()
    counts = dict(registered.annotate(day=TruncDate("created_at")).order_by()
                  .values("day").annotate(total=Count("pk")).values_list("day", "total"))
    first = timezone.localtime(start).date()
    last = timezone.localtime(now).date()
    trend = [
        {"date": first + timedelta(days=i), "count": counts.get(first + timedelta(days=i), 0)}
        for i in range((last - first).days + 1)
    ]
    orders = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__gte=start, verified_at__lt=now,
    )
    revenue = dict(orders.annotate(day=TruncDate("verified_at")).order_by()
                   .values("day").annotate(total=Sum("amount_toman")).values_list("day", "total"))
    revenue_trend = [{"date": point["date"], "count": revenue.get(point["date"], 0)} for point in trend]
    revenue_max = max((point["count"] for point in revenue_trend), default=0)
    for point in revenue_trend:
        point["height"] = round(100 * point["count"] / revenue_max) if revenue_max else 0
    maximum = max((point["count"] for point in trend), default=0)
    for point in trend:
        point["height"] = round(100 * point["count"] / maximum) if maximum else 0
    return {
        "finance": finance, "growth": growth, "trend": trend,
        "revenue_trend": revenue_trend, "revenue_max": revenue_max,
        "paying_buyers": orders.filter(amount_toman__gt=0).values("salon_id").distinct().count(),
        "registered": sum(point["count"] for point in trend),
        "previous_registered": previous, "trend_max": maximum,
        "sales_due": SalesLead.objects.filter(next_followup__lte=now)
            .exclude(stage__in=["won", "lost"]).count(),
    }


@platform_required
def overview(request):
    days = _last_days(request)
    return render(request, "platform_admin/overview.html", {
        "days": days,
        "executive": _executive_overview(days),
        "command": command_center_snapshot(days=days),
        "followups": followup_queue(),
        "kpis": _stats(days),
        "latest_salons": Salon.objects.order_by("-created_at")[:6],
        "latest_tickets": SupportTicket.objects.select_related("salon").order_by("-last_activity_at")[:6],
        "recent_audit": AuditLog.objects.select_related("salon", "actor").order_by("-created_at")[:7],
    })


@platform_required
def salons(request):
    import csv
    from apps.platform_admin.models import PlatformSubscriptionOrder

    q = (request.GET.get("q") or "").strip()[:80]
    status = (request.GET.get("status") or "").strip()
    booking = request.GET.get("booking", "")
    if booking not in ("on", "off"):
        booking = ""
    now = timezone.now()
    valid = Q(platform_subscription__status=SalonSubscription.Status.ACTIVE,
              platform_subscription__starts_at__lte=now,
              platform_subscription__ends_at__gt=now)
    expiring = valid & Q(platform_subscription__ends_at__lte=now + timedelta(days=7))
    payment = PlatformSubscriptionOrder.objects.filter(
        salon_id=OuterRef("pk"), plan_id=OuterRef("platform_subscription__plan_id"),
        status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now,
        amount_toman__gt=0,
    )
    owners = SalonMembership.objects.filter(
        salon_id=OuterRef("pk"), role=SalonMembership.Role.OWNER, is_active=True,
    ).order_by("created_at", "pk")
    events = PlatformActivityEvent.objects.filter(salon_id=OuterRef("pk"), occurred_at__lte=now).order_by("-occurred_at")
    base = Salon.objects.annotate(verified_purchase=Exists(payment))
    filters = {
        "active": Q(is_active=True), "inactive": Q(is_active=False),
        "setup": Q(settings__onboarding_completed_at__isnull=True),
        "paid": valid & Q(verified_purchase=True), "expiring": expiring,
    }
    totals = base.aggregate(total=Count("pk"), **{
        key: Count("pk", filter=value) for key, value in filters.items()
    })
    qs = base.select_related("settings", "platform_subscription__plan").annotate(
        owners_count=Count("memberships", filter=Q(memberships__role=SalonMembership.Role.OWNER,
                           memberships__is_active=True), distinct=True),
        members_count=Count("memberships", distinct=True),
        owner_name=Subquery(owners.values("user__full_name")[:1]),
        last_activity=Subquery(events.values("occurred_at")[:1]),
    )
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(slug__icontains=q) |
                       Q(city__icontains=q) | Q(public_phone__icontains=q) |
                       Q(address__icontains=q))
    if status in filters:
        qs = qs.filter(filters[status])
    else:
        status = ""
    if booking:
        qs = qs.filter(is_accepting_bookings=(booking == "on"))
    sort = (request.GET.get("sort") or "newest").strip()
    ordering = {
        "newest": ("-created_at", "pk"), "oldest": ("created_at", "pk"),
        "name": ("name", "pk"), "activity": (F("last_activity").desc(nulls_last=True), "pk"),
    }
    if sort not in ordering:
        sort = "newest"
    qs = qs.order_by(*ordering[sort])
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="beautyos-salons.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        def safe(value):
            value = str(value or "")
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value
        writer.writerow(["سالن", "شهر", "شماره عمومی", "مالک", "اعضا", "فعال", "راه‌اندازی", "رزرو آنلاین", "پلن", "پایان اشتراک", "آخرین فعالیت ثبت‌شده"])
        for salon in qs.iterator(chunk_size=500):
            subscription = getattr(salon, "platform_subscription", None)
            writer.writerow([safe(salon.name), safe(salon.city), safe(salon.public_phone),
                safe(salon.owner_name), salon.members_count, salon.is_active,
                bool(getattr(getattr(salon, "settings", None), "onboarding_completed_at", None)),
                salon.is_accepting_bookings, safe(subscription.plan.name) if subscription else "",
                subscription.ends_at.isoformat() if subscription else "",
                salon.last_activity.isoformat() if salon.last_activity else ""])
        return response
    page = _page(request, qs, size=15)
    for salon in page:
        subscription = getattr(salon, "platform_subscription", None)
        salon.subscription_valid = bool(subscription and subscription.status == SalonSubscription.Status.ACTIVE
                                        and subscription.starts_at <= now < subscription.ends_at)
    params = request.GET.copy()
    for key in ("page", "export"):
        params.pop(key, None)
    return render(request, "platform_admin/salons.html", {
        "page": page, "q": q, "status": status, "sort": sort, "booking": booking,
        "totals": totals, "filter_query": params.urlencode(),
    })


@platform_required
def salon_detail(request, salon_id):
    salon = get_object_or_404(Salon.objects.select_related("settings"), pk=salon_id)
    performance_days = _last_days(request)
    members = SalonMembership.objects.filter(salon=salon).select_related("user").order_by("role", "user__full_name")
    gross = (
        Payment.objects.filter(salon=salon, paid_amount_toman__gt=0)
        .exclude(status=Payment.Status.REFUNDED)
        .aggregate(total=Sum("paid_amount_toman"))["total"] or 0
    )
    expenses = Expense.objects.filter(salon=salon).aggregate(total=Sum("amount_toman"))["total"] or 0
    now = timezone.now()
    activity_since = now - timedelta(days=30)
    prior_since = activity_since - timedelta(days=30)
    recent_activity = PlatformActivityEvent.objects.filter(
        salon=salon, occurred_at__gte=activity_since, occurred_at__lt=now,
    )
    previous_activity = PlatformActivityEvent.objects.filter(
        salon=salon, occurred_at__gte=prior_since, occurred_at__lt=activity_since,
    )
    activity_breakdown = list(recent_activity.values("kind").annotate(
        total=Sum("count"),
    ).order_by("-total"))
    kind_labels = dict(PlatformActivityEvent.Kind.choices)
    for item in activity_breakdown:
        item["label"] = kind_labels.get(item["kind"], item["kind"])
    subscription = SalonSubscription.objects.filter(salon=salon).select_related("plan").first()
    # Descriptive signals only: incomplete event instrumentation makes a churn
    # probability or numerical health score misleading at this stage.
    unresolved_tickets = SupportTicket.objects.filter(
        salon=salon, status__in=[SupportTicket.Status.OPEN, SupportTicket.Status.IN_PROGRESS],
    ).count()
    onboarding_complete = bool(salon.settings.onboarding_completed_at)
    current_count = recent_activity.aggregate(total=Sum("count"))["total"] or 0
    previous_count = previous_activity.aggregate(total=Sum("count"))["total"] or 0
    signals = []
    if not onboarding_complete:
        signals.append(("راه‌اندازی سالن هنوز تکمیل نشده", "تکمیل اطلاعات و خدمات اولیه را بررسی کنید."))
    if unresolved_tickets:
        signals.append(("درخواست پشتیبانی باز", "پیگیری درخواست‌های باز این سالن در اولویت قرار گیرد."))
    if previous_count and not current_count:
        signals.append(("کاهش فعالیت ثبت‌شده", "در دوره قبل رویداد وجود داشته اما در ۳۰ روز اخیر رویدادی ثبت نشده است."))
    if subscription and subscription.ends_at <= now:
        signals.append(("تاریخ اشتراک گذشته", "اعتبار و وضعیت تمدید را بررسی کنید؛ این مورد اثبات عدم پرداخت نیست."))
    if not signals:
        signals.append(("هشدار قطعی ثبت نشده", "داده‌های فعالیت هنوز پوشش کامل ندارند؛ این وضعیت به معنی سلامت قطعی سالن نیست."))

    return render(request, "platform_admin/salon_detail.html", {
        "salon": salon,
        "performance": salon_product_performance(salon=salon, days=performance_days),
        "feature_adoption": salon_feature_adoption(salon=salon, days=performance_days),
        "subscription": subscription,
        "salon_signals": signals,
        "unresolved_tickets": unresolved_tickets,
        "activity_current": recent_activity.aggregate(total=Sum("count"))["total"] or 0,
        "activity_previous": previous_activity.aggregate(total=Sum("count"))["total"] or 0,
        "activity_breakdown": activity_breakdown,
        "activity_latest": recent_activity.order_by("-occurred_at")[:8],
        "members": members,
        "metrics": {
            "customers": Customer.objects.filter(salon=salon, is_deleted=False).count(),
            "services": Service.objects.filter(salon=salon, is_deleted=False).count(),
            "specialists": StaffProfile.objects.filter(salon=salon, is_deleted=False).count(),
            "bookings": Appointment.objects.filter(salon=salon).count(),
            "online_bookings": Appointment.objects.filter(salon=salon, source=Appointment.Source.PUBLIC).count(),
            "receipts": int(gross), "expenses": int(expenses),
        },
        "tickets": SupportTicket.objects.filter(salon=salon)[:5],
        "audit_logs": AuditLog.objects.filter(salon=salon).select_related("actor").order_by("-created_at")[:12],
    })


@platform_required
@require_POST
def salon_status(request, salon_id):
    action = request.POST.get("action")
    reason = (request.POST.get("reason") or "").strip()[:500]
    if action not in ("activate", "deactivate") or len(reason) < 8:
        messages.error(request, "برای تغییر وضعیت، اقدام معتبر و دلیل حداقل ۸ کاراکتری لازم است.")
        return redirect("platform_admin:salon_detail", salon_id=salon_id)
    with transaction.atomic():
        salon = get_object_or_404(Salon.objects.select_for_update(), pk=salon_id)
        new_value = action == "activate"
        if salon.is_active != new_value:
            salon.is_active = new_value
            salon.save(update_fields=["is_active", "updated_at"])
            _audit(request, AuditLog.Action.SECURITY, "platform_salon_status",
                   salon.pk, f"وضعیت سالن به {'فعال' if new_value else 'غیرفعال'} تغییر یافت: {reason}", salon)
    messages.success(request, "وضعیت سالن ثبت شد. وضعیت رزرو آنلاین به‌صورت خودکار تغییر نمی‌کند.")
    return redirect("platform_admin:salon_detail", salon_id=salon_id)


@platform_required
def users(request):
    from django import forms
    from urllib.parse import urlencode
    from apps.core.widgets import JalaliDateWidget

    class RegistrationFilter(forms.Form):
        start = forms.DateField(required=False, widget=JalaliDateWidget(max_iso="today"), label="ثبت‌نام از")
        end = forms.DateField(required=False, widget=JalaliDateWidget(max_iso="today"), label="تا تاریخ")

        def clean(self):
            data = super().clean()
            if data.get("start") and data.get("end") and data["start"] > data["end"]:
                self.add_error("end", "تاریخ پایان نباید قبل از شروع باشد.")
            return data

    q = (request.GET.get("q") or "").strip()[:80]
    status = request.GET.get("status", "")
    role = request.GET.get("role", "")
    membership = request.GET.get("membership", "")
    sort = request.GET.get("sort", "newest")
    if status == "operators":
        role, status = "admin", ""
    status = status if status in ("active", "inactive") else ""
    role = role if role in ("admin", "staff", "salon") else ""
    membership = membership if membership in ("yes", "no") else ""
    orders = {"newest": ("-created_at", "pk"), "oldest": ("created_at", "pk"),
              "name": ("full_name", "pk"), "login": (F("last_login").desc(nulls_last=True), "pk")}
    sort = sort if sort in orders else "newest"
    summary = User.objects.aggregate(total=Count("pk"), active=Count("pk", filter=Q(is_active=True)),
        inactive=Count("pk", filter=Q(is_active=False)),
        admins=Count("pk", filter=Q(is_active=True, is_superuser=True)))
    qs = User.objects.annotate(salons_count=Count("salon_memberships", distinct=True))
    if q:
        digits = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        phone = digits[1:] if digits.startswith("09") else digits
        qs = qs.filter(Q(phone__icontains=phone) | Q(full_name__icontains=q))
    if status:
        qs = qs.filter(is_active=status == "active")
    if role == "admin":
        qs = qs.filter(is_superuser=True)
    elif role == "staff":
        qs = qs.filter(is_superuser=False, is_staff=True)
    elif role == "salon":
        qs = qs.filter(is_superuser=False, is_staff=False)
    if membership == "yes":
        qs = qs.filter(salons_count__gt=0)
    elif membership == "no":
        qs = qs.filter(salons_count=0)
    dates = RegistrationFilter(request.GET)
    if dates.is_valid():
        if dates.cleaned_data.get("start"):
            qs = qs.filter(created_at__date__gte=dates.cleaned_data["start"])
        if dates.cleaned_data.get("end"):
            qs = qs.filter(created_at__date__lte=dates.cleaned_data["end"])
    else:
        qs = qs.none()
    page = _page(request, qs.order_by(*orders[sort]), size=15)
    params = {"q":q,"status":status,"role":role,"membership":membership,"sort":sort,
              "start":request.GET.get("start","")[:30],"end":request.GET.get("end","")[:30]}
    return render(request, "platform_admin/users.html", {
        "page":page,"summary":summary,"dates":dates,"page_query":urlencode(params),**params,
        "roles":[("", "همه حساب‌ها"),("admin","مدیر پلتفرم"),("staff","کارمند سیستم"),("salon","کاربر عادی")],
        "sorts":[("newest","جدیدترین"),("oldest","قدیمی‌ترین"),("name","نام کاربر"),("login","آخرین ورود")],
    })


@platform_required
def user_detail(request, user_id):
    person = get_object_or_404(User, pk=user_id)
    memberships = SalonMembership.objects.filter(user=person).select_related("salon").order_by("-created_at")
    recent_events = AuditLog.objects.filter(actor=person).select_related("salon").order_by("-created_at")[:20]
    return render(request, "platform_admin/user_detail.html", {
        "person": person, "memberships": memberships, "events": recent_events,
    })


@platform_required
@require_POST
def user_status(request, user_id):
    action = request.POST.get("action")
    reason = (request.POST.get("reason") or "").strip()[:500]
    if action not in ("activate", "deactivate") or len(reason) < 8:
        messages.error(request, "اقدام معتبر و دلیل حداقل ۸ کاراکتری لازم است.")
        return redirect("platform_admin:user_detail", user_id=user_id)
    with transaction.atomic():
        person = get_object_or_404(User.objects.select_for_update(), pk=user_id)
        if person.is_superuser or person.pk == request.user.pk:
            raise PermissionDenied("ویرایش وضعیت مدیران مرکزی از این صفحه مجاز نیست.")
        next_state = action == "activate"
        if person.is_active != next_state:
            person.is_active = next_state
            person.save(update_fields=["is_active", "updated_at"])
            _audit(request, AuditLog.Action.SECURITY, "platform_user_status", person.pk,
                   f"وضعیت کاربر به {'فعال' if next_state else 'غیرفعال'} تغییر یافت: {reason}")
    messages.success(request, "وضعیت کاربر به‌روزرسانی شد.")
    return redirect("platform_admin:user_detail", user_id=user_id)


@platform_required
def reports(request):
    """Period analytics using existing domain services; no writes or private customer rows."""
    import csv
    from apps.platform_admin.saas_finance import finance_metrics
    from apps.platform_admin.growth_dashboard import growth_metrics
    from apps.platform_admin.sales_metrics import sales_metrics
    from apps.platform_admin.support_center import sla_status

    days = _last_days(request, 30)
    tab = request.GET.get("tab", "overview")
    if tab == "finance":
        destination = reverse("platform_admin:saas_finance") + f"?days={days}"
        if request.GET.get("export") == "csv":
            destination += "&export=csv"
        return redirect(destination)
    tabs = [("overview", "نمای کلی"), ("growth", "رشد و جذب"),
            ("salons", "تحلیل محصول"), ("retention", "نگهداشت"),
            ("sales", "فروش"), ("support", "پشتیبانی"), ("subscriptions", "اشتراک‌ها")]
    if tab not in dict(tabs):
        tab = "overview"
    now = timezone.now()
    start = now - timedelta(days=days)
    prior = start - timedelta(days=days)
    context = {"days": days, "tab": tab, "tabs": tabs,
               "start": start, "end": now, "tab_label": dict(tabs)[tab]}
    metrics, rows, charts, links = [], [], [], []

    def metric(label, value, note="", unit=""):
        metrics.append({"label": label, "value": value, "note": note, "unit": unit})

    def compare(label, current, previous, unit=""):
        rows.append({"label": label, "current": current, "previous": previous,
                     "difference": current - previous,
                     "percent": round(100 * (current - previous) / previous, 1) if previous else None,
                     "unit": unit})

    def distribution(title, items, note="", kind="distribution"):
        items = list(items)
        maximum = max((item[1] for item in items), default=0)
        charts.append({"title": title, "note": note, "kind": kind, "maximum": maximum,
                       "points": [{"label": label, "count": count,
                                   "height": round(100 * count / maximum, 2) if maximum else 0}
                                  for label, count in items]})

    def daily(title, queryset, field):
        counts = dict(queryset.filter(**{field + "__gte": start, field + "__lt": now})
                      .annotate(day=TruncDate(field)).order_by().values("day")
                      .annotate(total=Count("pk")).values_list("day", "total"))
        first, last = timezone.localtime(start).date(), timezone.localtime(now).date()
        points = [(first + timedelta(days=i), counts.get(first + timedelta(days=i), 0))
                  for i in range((last - first).days + 1)]
        distribution(title, [(jdatetime.date.fromgregorian(date=d).strftime("%m/%d"), n)
                             for d, n in points], "روزهای بدون رکورد مقدار صفر دارند.", kind="line")

    if tab == "overview":
        from apps.platform_admin.models import PlatformSubscriptionOrder, SalesLead
        data = finance_metrics(days=days, now=now)
        growth = growth_metrics(days=days, now=now)
        orders = PlatformSubscriptionOrder.objects.filter(
            status=PlatformSubscriptionOrder.Status.VERIFIED, amount_toman__gt=0,
        )
        buyers = orders.filter(verified_at__gte=start, verified_at__lt=now).values("salon_id").distinct().count()
        prior_buyers = orders.filter(verified_at__gte=prior, verified_at__lt=start).values("salon_id").distinct().count()
        new_salons = Salon.objects.filter(created_at__gte=start, created_at__lt=now)
        metric("وصول خالص اشتراک", data["net_receipts"], "پس از بازپرداخت", "تومان")
        metric("سالن خریدار", buyers, "خرید تأییدشده با مبلغ مثبت در بازه")
        metric("اشتراک معتبر", data["health"]["valid_active"], "وضعیت فعلی؛ مستقل از پرداخت")
        metric("سالن جدید", new_salons.count())
        metric("هزینه ثبت‌شده", data["costs"]["total"], "", "تومان")
        metric("نرخ تبدیل مشاهده‌شده", growth["ratio"], "سرنخ به خرید", "٪")
        compare("وصول ناخالص اشتراک", data["receipts"], data["previous_receipts"], "تومان")
        compare("سالن خریدار", buyers, prior_buyers)
        compare("سالن جدید", new_salons.count(), Salon.objects.filter(created_at__gte=prior, created_at__lt=start).count())
        compare("سرنخ جدید", SalesLead.objects.filter(created_at__gte=start, created_at__lt=now).count(),
                SalesLead.objects.filter(created_at__gte=prior, created_at__lt=start).count())
        verified = PlatformSubscriptionOrder.objects.filter(status=PlatformSubscriptionOrder.Status.VERIFIED,
                      verified_at__gte=start, verified_at__lt=now)
        counts = dict(verified.annotate(day=TruncDate("verified_at")).order_by().values("day")
                      .annotate(total=Sum("amount_toman")).values_list("day", "total"))
        first, last = timezone.localtime(start).date(), timezone.localtime(now).date()
        dates = [first + timedelta(days=i) for i in range((last-first).days+1)]
        distribution("روند روزانه وصول اشتراک", [(jdatetime.date.fromgregorian(date=d).strftime("%m/%d"), counts.get(d, 0)) for d in dates],
                     "تومان؛ وصول تأییدشده پیش از بازپرداخت", kind="line")
        context["coverage"] = "وصولی سالن‌ها درآمد BeautyOS نیست. خالص جریان نقد ثبت‌شده معادل سود حسابداری نیست."
        links = [("گزارش مالی", "platform_admin:saas_finance"), ("اشتراک‌ها", "platform_admin:subscriptions")]
    elif tab == "salons":
        performance = product_performance(days=days, now=now)
        for item in performance["comparison"]:
            compare(item["label"], item["current"], item["previous"])
        current = {item["key"]: item["current"] for item in performance["comparison"]}
        metric("سالن دارای نوبت جدید", performance["active_booking_salons"])
        metric("سالن دارای مشتری جدید", performance["active_customer_salons"])
        metric("نوبت تکمیل‌شده", Appointment.objects.filter(created_at__gte=start, created_at__lt=now,
               status=Appointment.Status.COMPLETED).count(), "نوبت‌های ایجادشده در بازه")
        metric("نوبت جدید", current["appointments"])
        metric("مشتری جدید سالن‌ها", current["customers"])
        metric("سهم رزرو آنلاین", performance["online_share"], "از نوبت‌های ایجادشده", "٪")
        daily("روند روزانه نوبت‌ها", Appointment.objects.all(), "created_at")
        context["coverage"] = performance["coverage_note"]
        links = [("پرونده سالن‌ها", "platform_admin:salons"), ("تحلیل محصول", "platform_admin:bi_dashboard")]
    elif tab == "growth":
        data = growth_metrics(days=days, now=now)
        metric("سرنخ جدید", data["totals"]["total"])
        metric("سرنخ متصل به سالن", data["totals"]["linked"])
        metric("سرنخ دارای خرید مشاهده‌شده", data["totals"]["purchased"])
        metric("نرخ تبدیل مشاهده‌شده", data["ratio"], "نه انتساب قطعی بازاریابی", "٪")
        daily("روند ثبت سالن‌ها", Salon.objects.all(), "created_at")
        distribution("منابع ثبت‌شده جذب", [(r["source"] or "نامشخص", r["total"]) for r in data["sources"]])
        context["coverage"] = "گروه سرنخ‌ها بر اساس روزهای تقویمی محلی انتخاب می‌شود؛ منبع ثبت‌شده اثبات انتساب تبلیغاتی نیست."
        links = [("بازاریابی و رشد", "platform_admin:growth_dashboard"), ("مسیر فعال‌سازی", "platform_admin:bi_journey")]
    elif tab == "retention":
        data = command_center_snapshot(days=days, now=now)
        metric("سالن فعال در محصول", data["usage_active"], "فعالیت ردیابی‌شده")
        metric("نرخ بازگشت استفاده", data["retention"] if data["cohort_size"] else None, "", "٪")
        metric("بدون فعالیت مشاهده‌شده", data["prior_inactive"], "نه ریزش قطعی")
        metric("رویدادهای ثبت‌شده", data["usage_events"])
        compare("سالن فعال در محصول", data["usage_active"], data["usage_previous"])
        distribution("استفاده از قابلیت‌ها", [(r["label"], r["count"]) for r in data["features"]])
        context["coverage"] = data["coverage_note"]
        links = [("تحلیل گروهی نگهداشت", "platform_admin:bi_cohorts"), ("تحلیل محصول", "platform_admin:bi_dashboard")]
    elif tab == "sales":
        data = sales_metrics(days=days, now=now)
        metric("سرنخ جدید", data["cohort_total"])
        metric("سفارش تأییدشده", data["paid_orders"])
        metric("فعالیت فروش", data["activities"])
        metric("پیگیری عقب‌افتاده", data["overdue"], "وضعیت فعلی")
        distribution("توزیع مراحل فعلی فروش", [(r["label"], r["count"]) for r in data["stages"]], "نمای فعلی مراحل؛ قیف تاریخی نیست.")
        links = [("داشبورد فروش", "platform_admin:sales_dashboard"), ("کانبان فروش", "platform_admin:sales_board")]
    elif tab == "subscriptions":
        data = finance_metrics(days=days, now=now)
        health = data["health"]
        metric("اشتراک معتبر", health["valid_active"], "وضعیت فعلی")
        metric("انقضا تا ۷ روز", health["expiring_soon"], "وضعیت فعلی")
        metric("آزمایشی معتبر", health["trial_valid"], "وضعیت فعلی")
        metric("در انتظار پرداخت", health["past_due"], "وضعیت فعلی")
        metric("خرید تکراری", data["repeat_orders"], "نه نرخ تمدید")
        metric("خریداران بازه", data["buyers"])
        distribution("وضعیت ثبت‌شده اشتراک‌ها", [(label, SalonSubscription.objects.filter(status=key).count()) for key,label in SalonSubscription.Status.choices])
        context["coverage"] = "وضعیت فعلی اشتراک با تأیید پرداخت متفاوت است؛ نرخ تمدید و ریزش بدون تاریخچه کافی نمایش داده نمی‌شود."
        links = [("مدیریت اشتراک‌ها", "platform_admin:subscriptions"), ("گزارش مالی", "platform_admin:saas_finance")]
    else:
        tickets = SupportTicket.objects.filter(created_at__gte=start, created_at__lt=now)
        counts = {"met": 0, "late": 0, "unknown": 0, "overdue": 0, "pending": 0}
        for ticket in tickets.iterator():
            counts[sla_status(ticket, now)] += 1
        metric("درخواست جدید", tickets.count())
        metric("درخواست باز", SupportTicket.objects.filter(status__in=["open", "in_progress"]).count(), "وضعیت فعلی")
        metric("حل‌شده در بازه", SupportTicket.objects.filter(first_resolved_at__gte=start, first_resolved_at__lt=now).count(), "اولین حل ثبت‌شده")
        metric("پاسخ در مهلت", counts["met"], "از درخواست‌های ایجادشده در بازه")
        distribution("وضعیت مهلت پاسخ", [(label, counts[key]) for key, label in
                     (("met", "در مهلت"), ("late", "دیرهنگام"), ("unknown", "نامشخص"),
                      ("overdue", "سررسید گذشته"), ("pending", "در انتظار"))])
        context["coverage"] = "گزارش مهلت پاسخ بر اساس اولین پاسخ عمومی ثبت‌شده است؛ سابقه ثبت‌نشده نامشخص محسوب می‌شود."
        links = [("مرکز پشتیبانی", "platform_admin:support_center"), ("درخواست‌ها", "platform_admin:support")]
    context.update(metrics=metrics, comparison=rows, charts=charts,
                   report_links=[{"label": label, "url": reverse(route)} for label, route in links])
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = "attachment; filename=beautyos-report.csv"
        response["Cache-Control"] = "no-store"
        response.write("\ufeff")
        writer = csv.writer(response)
        def safe(value):
            value = str(value)
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value
        writer.writerow(["گزارش", context["tab_label"], "بازه روز", days])
        writer.writerow(["شاخص", "مقدار", "واحد", "توضیح"])
        for m in metrics:
            writer.writerow([m["label"], m["value"] if m["value"] is not None else "", m["unit"], safe(m["note"])])
        writer.writerow(["شاخص", "جاری", "قبل", "تغییر", "درصد تغییر", "واحد"])
        for row in rows:
            writer.writerow([row["label"], row["current"], row["previous"], row["difference"],
                             row["percent"] if row["percent"] is not None else "", row["unit"]])
        for chart in charts:
            writer.writerow([chart["title"], chart["note"]])
            for point in chart["points"]:
                writer.writerow([safe(point["label"]), point["count"]])
        return response
    return render(request, "platform_admin/reports.html", context)


@platform_required
def support_tickets(request):
    from urllib.parse import urlencode
    from apps.platform_admin.support_center import TARGETS, sla_status, staff
    from apps.platform_admin.models import SupportKnowledge
    from apps.core.widgets import JalaliDateWidget
    from django import forms

    class Filters(forms.Form):
        q = forms.CharField(required=False, max_length=80, label="جستجو")
        status = forms.ChoiceField(required=False, choices=[("", "همه وضعیت‌ها"), *SupportTicket.Status.choices], label="وضعیت")
        priority = forms.ChoiceField(required=False, choices=[("", "همه اولویت‌ها"), *SupportTicket.Priority.choices], label="اولویت")
        category = forms.ChoiceField(required=False, choices=[("", "همه دسته‌ها"), *SupportTicket.Category.choices], label="دسته‌بندی")
        owner = forms.ModelChoiceField(required=False, queryset=staff(), label="مسئول")
        scope = forms.ChoiceField(required=False, choices=[("", "همه"), ("unassigned", "بدون مسئول"), ("overdue", "سررسید گذشته"), ("unanswered", "بدون پاسخ نخست")], label="صف عملیاتی")
        start = forms.DateField(required=False, widget=JalaliDateWidget(), label="از تاریخ ثبت")
        end = forms.DateField(required=False, widget=JalaliDateWidget(), label="تا تاریخ ثبت")
        sort = forms.ChoiceField(required=False, choices=[("", "آخرین فعالیت"), ("oldest", "قدیمی‌ترین"), ("priority", "فوریت")], label="ترتیب")
        def clean(self):
            data = super().clean()
            if data.get("start") and data.get("end") and data["start"] > data["end"]:
                raise forms.ValidationError("بازه تاریخ معتبر نیست.")
            return data

    form = Filters(request.GET)
    qs = SupportTicket.objects.select_related("salon", "opened_by", "assigned_to")
    now = timezone.now()
    open_states = ["open", "in_progress"]
    overdue = Q(pk__in=[])
    for priority, hours in TARGETS.items():
        overdue |= Q(priority=priority, created_at__lt=now-timedelta(hours=hours))
    overdue &= Q(status__in=open_states, first_staff_reply_at__isnull=True)
    if form.is_valid():
        data = form.cleaned_data
        q = data.get("q", "").strip()
        if q:
            lookup = Q(title__icontains=q) | Q(salon__name__icontains=q)
            number = q.lstrip("#").strip()
            if number.isdecimal() and len(number)<19:
                lookup |= Q(pk=int(number))
            qs = qs.filter(lookup)
        for key in ("status", "priority", "category"):
            if data.get(key):
                qs = qs.filter(**{key:data[key]})
        if data.get("owner"):
            qs = qs.filter(assigned_to=data["owner"])
        if data.get("scope") == "unassigned":
            qs = qs.filter(status__in=open_states, assigned_to__isnull=True)
        elif data.get("scope") == "overdue":
            qs = qs.filter(overdue)
        elif data.get("scope") == "unanswered":
            qs = qs.filter(status__in=open_states, first_staff_reply_at__isnull=True)
        if data.get("start"):
            qs = qs.filter(created_at__date__gte=data["start"])
        if data.get("end"):
            qs = qs.filter(created_at__date__lte=data["end"])
        if data.get("sort") == "oldest":
            qs = qs.order_by("created_at", "pk")
        elif data.get("sort") == "priority":
            from django.db.models import Case, When, Value, IntegerField
            qs = qs.annotate(priority_rank=Case(When(priority="urgent",then=Value(0)),When(priority="high",then=Value(1)),default=Value(2),output_field=IntegerField())).order_by("priority_rank","created_at","pk")
        else:
            qs = qs.order_by("-last_activity_at","-pk")
    else:
        qs = qs.none()
    page = _page(request, qs, size=20)
    selected = None
    raw = request.GET.get("ticket","")
    if raw.isascii() and raw.isdigit() and len(raw)<19:
        selected = get_object_or_404(qs, pk=int(raw))
    elif page.object_list:
        selected = page.object_list[0]
    labels = {"met":"در مهلت","late":"پاسخ دیرهنگام","unknown":"نامشخص","overdue":"سررسید گذشته","pending":"در انتظار پاسخ"}
    def decorate(ticket):
        ticket.sla_state = sla_status(ticket,now)
        ticket.sla_label = labels[ticket.sla_state]
        deadline = ticket.created_at + timedelta(hours=TARGETS[ticket.priority])
        ticket.sla_minutes = int(abs((deadline-now).total_seconds())/60)
        return ticket
    for ticket in page:
        decorate(ticket)
    if selected:
        decorate(selected)
    params = {key:request.GET[key] for key in form.fields if request.GET.get(key)}
    return render(request, "platform_admin/support.html", {
        "page":page,"filter_form":form,"ticket":selected,"thread":selected.messages.select_related("author").all() if selected else [],
        "reply_form":MessageForm(),"statuses":SupportTicket.Status.choices,"priorities":SupportTicket.Priority.choices,
        "agents":staff(),"knowledge":SupportKnowledge.objects.filter(is_active=True).order_by("title")[:50],
        "filter_query":urlencode(params),"ticket_query":urlencode({**params,"page":page.number}),
        "filtered":bool(params),"quick_status":request.GET.get("status",""),"quick_scope":request.GET.get("scope",""),
    })


@platform_required
def ticket_detail(request, ticket_id):
    ticket = get_object_or_404(SupportTicket.objects.select_related("salon", "opened_by"), pk=ticket_id)
    return render(request, "platform_admin/ticket_detail.html", {
        "ticket": ticket,
        "thread": ticket.messages.select_related("author").all(),
        "reply_form": MessageForm(),
        "statuses": SupportTicket.Status.choices,
        "priorities": SupportTicket.Priority.choices,
    })


@platform_required
@require_POST
def ticket_reply(request, ticket_id):
    action = request.POST.get("action", "reply")
    with transaction.atomic():
        ticket = get_object_or_404(SupportTicket.objects.select_for_update(), pk=ticket_id)
        if action == "reply":
            form = MessageForm(request.POST)
            if not form.is_valid():
                messages.error(request, "پاسخ خالی یا نامعتبر است؛ متن را بررسی کنید.")
                return redirect(reverse("platform_admin:support")+"?ticket="+str(ticket_id)) if request.POST.get("inbox") == "1" else redirect("platform_admin:ticket_detail", ticket_id=ticket_id)
            SupportMessage.objects.create(
                ticket=ticket, author=request.user, body=form.cleaned_data["body"],
                is_internal=request.POST.get("is_internal") == "on",
            )
            if request.POST.get("is_internal") != "on" and ticket.first_staff_reply_at is None:
                ticket.first_staff_reply_at = timezone.now()
                ticket.first_staff_reply_by = request.user
            if ticket.status in (SupportTicket.Status.OPEN, SupportTicket.Status.RESOLVED):
                ticket.status = SupportTicket.Status.IN_PROGRESS
        elif action == "status":
            status = request.POST.get("status")
            priority = request.POST.get("priority")
            if status not in SupportTicket.Status.values or priority not in SupportTicket.Priority.values:
                messages.error(request, "وضعیت یا اولویت معتبر نیست.")
                return redirect(reverse("platform_admin:support")+"?ticket="+str(ticket_id)) if request.POST.get("inbox") == "1" else redirect("platform_admin:ticket_detail", ticket_id=ticket_id)
            ticket.status, ticket.priority = status, priority
            if status in ("resolved", "closed") and ticket.first_resolved_at is None:
                ticket.first_resolved_at = timezone.now()
        else:
            raise PermissionDenied
        ticket.last_activity_at = timezone.now()
        ticket.save(update_fields=["status", "priority", "last_activity_at", "updated_at", "first_staff_reply_at", "first_staff_reply_by", "first_resolved_at"])
        _audit(request, AuditLog.Action.UPDATE, "platform_support", ticket.pk,
               "پاسخ یا وضعیت پشتیبانی به‌روز شد", ticket.salon)
    messages.success(request, "تغییرات درخواست پشتیبانی ثبت شد.")
    return redirect(reverse("platform_admin:support")+"?ticket="+str(ticket_id)) if request.POST.get("inbox") == "1" else redirect("platform_admin:ticket_detail", ticket_id=ticket_id)


@platform_required
@require_http_methods(["GET"])
def articles(request):
    from urllib.parse import urlencode
    q = (request.GET.get("q") or "").strip()[:80]
    status = request.GET.get("status", "")
    category = request.GET.get("category", "")[:80]
    sort = request.GET.get("sort", "newest")
    orders = {"newest": ("-created_at", "-pk"), "oldest": ("created_at", "pk"),
              "updated": ("-updated_at", "-pk"), "title": ("title", "pk")}
    if sort not in orders:
        sort = "newest"
    base = BlogPost.objects.all()
    qs = base
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(category__icontains=q))
    if status in BlogPost.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    if category:
        qs = qs.filter(category=category)
    page = _page(request, qs.order_by(*orders[sort]))
    params = {"q": q, "category": category, "sort": sort, "status": status}
    tabs = [(label, key, urlencode({**params, "status": key})) for key, label in
            [("", "همه مقالات"), *BlogPost.Status.choices]]
    return render(request, "platform_admin/articles.html", {
        "page": page, "q": q, "status": status, "category": category, "sort": sort,
        "categories": base.exclude(category="").order_by("category").values_list("category", flat=True).distinct(),
        "has_articles": base.exists(), "filtered": bool(q or status or category),
        "tabs": tabs, "filter_query": urlencode(params), "now": timezone.now(),
    })


@platform_required
@require_http_methods(["GET"])
def article_preview(request, article_id):
    article = get_object_or_404(BlogPost, pk=article_id)
    response = render(request, "platform_admin/article_preview.html", {"article": article})
    response["Cache-Control"] = "private, no-store"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@platform_required
@require_POST
def article_action(request, article_id):
    action = request.POST.get("action")
    with transaction.atomic():
        article = get_object_or_404(BlogPost.objects.select_for_update(), pk=article_id)
        if action == "duplicate":
            copy = BlogPost.objects.create(title=("نسخه کپی · " + article.title)[:200],
                category=article.category, summary=article.summary, body=article.body,
                status=BlogPost.Status.DRAFT, cover_image=article.cover_image.name if article.cover_image else None)
            _audit(request, AuditLog.Action.CREATE, "platform_article", copy.pk, "نسخه پیش‌نویس مقاله ایجاد شد")
            messages.success(request, "نسخه پیش‌نویس ایجاد شد.")
            return redirect("platform_admin:article_edit", article_id=copy.pk)
        if action == "publish":
            if not article.body.strip() or not article.summary.strip():
                messages.error(request, "برای انتشار، متن کامل و خلاصه مقاله ضروری است.")
            elif article.status != BlogPost.Status.PUBLISHED:
                article.status = BlogPost.Status.PUBLISHED
                article.save()
                _audit(request, AuditLog.Action.UPDATE, "platform_article", article.pk, "مقاله منتشر شد")
                messages.success(request, "مقاله منتشر شد.")
        elif action == "draft":
            if article.status != BlogPost.Status.DRAFT:
                article.status = BlogPost.Status.DRAFT
                article.published_at = None
                article.save()
                _audit(request, AuditLog.Action.UPDATE, "platform_article", article.pk, "مقاله به پیش‌نویس بازگشت")
                messages.success(request, "مقاله به پیش‌نویس بازگشت.")
        elif action == "delete" and request.POST.get("confirmed") == "1":
            pk, title = article.pk, article.title
            article.delete()
            _audit(request, AuditLog.Action.DELETE, "platform_article", pk, f"مقاله «{title[:80]}» حذف شد")
            messages.success(request, "مقاله حذف شد.")
        else:
            messages.error(request, "عملیات معتبر نیست یا تأیید نشده است.")
    return redirect("platform_admin:articles")


@platform_required
@require_http_methods(["GET", "POST"])
def article_edit(request, article_id=None):
    article = get_object_or_404(BlogPost, pk=article_id) if article_id is not None else None
    if request.method == "POST":
        data = request.POST.copy()
        intent = data.get("intent")
        if intent in ("draft", "publish"):
            data["status"] = BlogPost.Status.DRAFT if intent == "draft" else BlogPost.Status.PUBLISHED
        form = ArticleForm(data, request.FILES, instance=article)
        if form.is_valid():
            with transaction.atomic():
                saved = form.save(commit=False)
                if saved.status == BlogPost.Status.DRAFT:
                    saved.published_at = None
                saved.save()
                _audit(request, AuditLog.Action.UPDATE if article else AuditLog.Action.CREATE,
                       "platform_article", saved.pk, f"مقاله «{saved.title[:80]}» ذخیره شد")
            messages.success(request, "مقاله ذخیره شد.")
            return redirect("platform_admin:article_edit", article_id=saved.pk)
    else:
        form = ArticleForm(instance=article)
    return render(request, "platform_admin/article_edit.html", {"article": article, "form": form})


@platform_required
def audit(request):
    from django import forms
    from urllib.parse import urlencode
    from apps.core.widgets import JalaliDateWidget

    if request.method != "GET":
        return HttpResponse(status=405, headers={"Allow": "GET"})
    now = timezone.now()
    today = timezone.localdate(now)
    days = _last_days(request)
    start = today - timedelta(days=days-1)
    base = AuditLog.objects.all()
    central = Q(metadata__scope="platform") | Q(entity_type="operations_record", salon__isnull=True)
    summary = base.aggregate(total=Count("pk"), today=Count("pk", filter=Q(created_at__date=today)),
        security=Count("pk", filter=Q(action=AuditLog.Action.SECURITY)),
        central=Count("pk", filter=central))
    daily = dict(base.filter(created_at__date__gte=start, created_at__lte=now).order_by()
        .annotate(day=TruncDate("created_at", tzinfo=timezone.get_current_timezone()))
        .values("day").annotate(total=Count("pk")).values_list("day","total"))
    dates = [start + timedelta(days=i) for i in range(days)]
    counts = [daily.get(day,0) for day in dates]
    maximum = max([1]+counts)
    points = " ".join(f"{20+i*560/(days-1):.2f},{126-n*106/maximum:.2f}" for i,n in enumerate(counts))
    class Filters(forms.Form):
        salon = forms.ModelChoiceField(queryset=Salon.objects.filter(audit_logs__isnull=False).distinct().order_by("name"), required=False, label="سالن")
        actor = forms.ModelChoiceField(queryset=User.objects.filter(pk__in=base.values("actor_id")).order_by("full_name"), required=False, label="اقدام‌کننده")
        start = forms.DateField(required=False, widget=JalaliDateWidget(max_iso="today"), label="از تاریخ")
        end = forms.DateField(required=False, widget=JalaliDateWidget(max_iso="today"), label="تا تاریخ")
        def clean(self):
            data = super().clean()
            if data.get("start") and data.get("end") and data["start"] > data["end"]:
                self.add_error("end", "تاریخ پایان قبل از شروع است.")
            return data
    filters = Filters(request.GET)
    action = request.GET.get("action","")
    action = action if action in AuditLog.Action.values else ""
    scope = request.GET.get("scope","")
    scope = scope if scope in ("security","central","salon","unknown") else ""
    q = request.GET.get("q","").strip()[:80]
    entity = request.GET.get("entity","")[:64]
    sort = "oldest" if request.GET.get("sort")=="oldest" else "newest"
    labels = {"financial_account":"حساب مالی","inventory_price":"قیمت محصول","appointment":"نوبت","invoice":"فاکتور","payment":"پرداخت","operations_record":"پرونده عملیاتی","support_ticket":"درخواست پشتیبانی","user":"کاربر","salon":"سالن","article":"مقاله","product":"محصول","customer":"مشتری"}
    entities = [(key,labels.get(key,key)) for key in base.exclude(entity_type="").order_by("entity_type").values_list("entity_type",flat=True).distinct()]
    logs = base.select_related("actor","salon")
    if scope=="security": logs=logs.filter(action=AuditLog.Action.SECURITY)
    elif scope=="central": logs=logs.filter(central)
    elif scope=="salon": logs=logs.exclude(central).filter(salon__isnull=False)
    elif scope=="unknown": logs=logs.exclude(central).filter(salon__isnull=True)
    if action: logs=logs.filter(action=action)
    if entity: logs=logs.filter(entity_type=entity)
    if q: logs=logs.filter(Q(message__icontains=q)|Q(entity_type__icontains=q)|Q(salon__name__icontains=q)|Q(actor__full_name__icontains=q)|Q(entity_id__iexact=q))
    if filters.is_valid():
        for key, lookup in (("salon","salon"),("actor","actor"),("start","created_at__date__gte"),("end","created_at__date__lte")):
            if filters.cleaned_data.get(key): logs=logs.filter(**{lookup:filters.cleaned_data[key]})
    else: logs=logs.none()
    page = _page(request, logs.order_by(*(("created_at","pk") if sort=="oldest" else ("-created_at","-pk"))), size=12)
    params = {"q":q,"action":action,"scope":scope,"entity":entity,"sort":sort,"days":days,
              **{key:request.GET.get(key,"")[:80] for key in ("salon","actor","start","end")}}
    query = urlencode(params)
    return_url = "?" + query + "&page=" + str(page.number)
    icons = {"create":"plus-circle","update":"pencil","delete":"trash-2","login":"log-in","security":"shield-alert"}
    def decorate(row):
        row.entity_label=labels.get(row.entity_type,"سایر موجودیت‌ها")
        row.action_icon=icons.get(row.action,"activity")
        row.scope_label=("مدیریت مرکزی" if (isinstance(row.metadata,dict) and row.metadata.get("scope")=="platform") or (row.entity_type=="operations_record" and not row.salon_id) else "سالن مرتبط" if row.salon_id else "نامشخص")
        return row
    for row in page: decorate(row)
    detail = None
    raw = request.GET.get("detail","")
    if raw:
        detail = decorate(get_object_or_404(logs,pk=raw)) if raw.isascii() and raw.isdigit() and len(raw)<19 else None
    return render(request,"platform_admin/audit.html",{
        **params,"page":page,"summary":summary,"filters":filters,"actions":AuditLog.Action.choices,
        "entities":entities,"query":query,"return_url":return_url,"detail":detail,
        "tabs":[(key,label,"?"+urlencode({**params,"scope":key,"action":""})) for key,label in (("","همه"),("security","امنیتی"),("central","مدیریت مرکزی"),("salon","سالن‌ها"),("unknown","محدوده نامشخص"))],
        "periods":[(n,"?"+urlencode({**params,"days":n})) for n in (7,30,90)],
        "points":points,"maximum":maximum,"chart_total":sum(counts),"ticks":[dates[i] for i in (0,(days-1)//4,(days-1)//2,3*(days-1)//4,days-1)],
    })


@platform_required
def system(request):
    return render(request, "platform_admin/system.html", {
        "diagnostics": {
            "debug_disabled": not settings.DEBUG,
            "sms_provider_configured": bool(getattr(settings, "BEAUTYOS_KAVENEGAR_API_KEY", "")),
            "automation_enabled": bool(getattr(settings, "BEAUTYOS_AUTOMATION_SEND_ENABLED", False)),
        },
        "tickets_open": SupportTicket.objects.filter(
            status__in=[SupportTicket.Status.OPEN, SupportTicket.Status.IN_PROGRESS]
        ).count(),
    })


# The salon support portal deliberately uses the existing tenant resolver and permissions.
@salon_required
@require_permission(P_SALON_SETTINGS)
def salon_support(request):
    from urllib.parse import urlencode
    base = SupportTicket.objects.filter(salon=request.salon)
    stats = base.aggregate(total=Count("pk"), open=Count("pk", filter=Q(status="open")),
        progress=Count("pk", filter=Q(status="in_progress")),
        done=Count("pk", filter=Q(status__in=["resolved", "closed"])))
    q = (request.GET.get("q") or "").strip()[:100]
    status = request.GET.get("status", "")
    priority = request.GET.get("priority", "")
    qs = base
    if q:
        lookup = Q(title__icontains=q)
        number = q.lstrip("#").strip()
        if number.isdecimal() and len(number) < 19:
            lookup |= Q(pk=int(number))
        qs = qs.filter(lookup)
    if status in SupportTicket.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    if priority in SupportTicket.Priority.values:
        qs = qs.filter(priority=priority)
    else:
        priority = ""
    return render(request, "platform_admin/salon_support.html", {
        "page": _page(request, qs.order_by("-last_activity_at", "-pk"), size=8),
        "stats": stats, "q": q, "status": status, "priority": priority,
        "statuses": SupportTicket.Status.choices, "priorities": SupportTicket.Priority.choices,
        "filter_query": urlencode({"q": q, "status": status, "priority": priority}),
    })


@salon_required
@require_permission(P_SALON_SETTINGS)
@require_http_methods(["GET", "POST"])
def salon_ticket_new(request):
    if request.method == "POST":
        form = TicketForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                ticket = form.save(commit=False)
                ticket.salon = request.salon
                ticket.opened_by = request.user
                ticket.save()
                SupportMessage.objects.create(
                    ticket=ticket, author=request.user,
                    body=form.cleaned_data["body"], is_internal=False,
                )
                _audit(request, AuditLog.Action.CREATE, "support_ticket", ticket.pk,
                       "درخواست پشتیبانی ایجاد شد", request.salon)
            messages.success(request, "درخواست شما ثبت شد.")
            return redirect("salon_support:detail", ticket_id=ticket.pk)
    else:
        form = TicketForm()
    return render(request, "platform_admin/salon_ticket_new.html", {"form": form})


@salon_required
@require_permission(P_SALON_SETTINGS)
@require_http_methods(["GET", "POST"])
def salon_ticket_detail(request, ticket_id):
    ticket = get_object_or_404(SupportTicket, pk=ticket_id, salon=request.salon)
    if request.method == "POST":
        if ticket.status == SupportTicket.Status.CLOSED:
            messages.error(request, "این درخواست بسته شده است؛ لطفاً درخواست تازه ثبت کنید.")
            return redirect("salon_support:detail", ticket_id=ticket.pk)
        form = MessageForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                ticket = SupportTicket.objects.select_for_update().get(pk=ticket.pk, salon=request.salon)
                if ticket.status == SupportTicket.Status.CLOSED:
                    messages.error(request, "این درخواست بسته شده است.")
                    return redirect("salon_support:detail", ticket_id=ticket.pk)
                SupportMessage.objects.create(
                    ticket=ticket, author=request.user,
                    body=form.cleaned_data["body"], is_internal=False,
                )
                if ticket.status == SupportTicket.Status.RESOLVED:
                    ticket.status = SupportTicket.Status.OPEN
                ticket.last_activity_at = timezone.now()
                ticket.save(update_fields=["last_activity_at", "status", "updated_at"])
            messages.success(request, "پیام شما ارسال شد.")
            return redirect("salon_support:detail", ticket_id=ticket.pk)
    else:
        form = MessageForm()
    return render(request, "platform_admin/salon_ticket_detail.html", {
        "ticket": ticket,
        "thread": ticket.messages.filter(is_internal=False).select_related("author"),
        "form": form,
    })


@platform_required
@require_http_methods(["GET"])
def public_inquiries(request):
    from urllib.parse import urlencode
    from django import forms
    from apps.core.widgets import JalaliDateWidget
    class Filters(forms.Form):
        q = forms.CharField(required=False,max_length=80,label="جستجو")
        status = forms.ChoiceField(required=False,choices=[("", "همه وضعیت‌ها"), *ContactInquiry.Status.choices],label="وضعیت")
        topic = forms.ChoiceField(required=False,choices=[("", "همه موضوعات"), *ContactInquiry.Topic.choices],label="موضوع")
        handler = forms.ChoiceField(required=False,choices=[("", "همه"), ("mine","پیگیری من"), ("none","بدون پیگیری‌کننده")],label="پیگیری‌کننده")
        start = forms.DateField(required=False,widget=JalaliDateWidget(),label="از تاریخ")
        end = forms.DateField(required=False,widget=JalaliDateWidget(),label="تا تاریخ")
        sort = forms.ChoiceField(required=False,choices=[("", "جدیدترین"), ("oldest","قدیمی‌ترین")],label="ترتیب")
        def clean(self):
            data=super().clean()
            if data.get("start") and data.get("end") and data["start"]>data["end"]:
                raise forms.ValidationError("بازه تاریخ معتبر نیست.")
            return data
    form=Filters(request.GET)
    qs=ContactInquiry.objects.select_related("handled_by")
    if form.is_valid():
        data=form.cleaned_data
        query=data.get("q","").strip()
        if query:
            match=Q(name__icontains=query)|Q(phone__icontains=query)|Q(email__icontains=query)|Q(message__icontains=query)
            number=query.lstrip("#")
            if number.isdecimal() and len(number)<19:
                match|=Q(pk=int(number))
            qs=qs.filter(match)
        for key in ("status","topic"):
            if data.get(key):
                qs=qs.filter(**{key:data[key]})
        if data.get("handler")=="mine":
            qs=qs.filter(handled_by=request.user)
        elif data.get("handler")=="none":
            qs=qs.filter(handled_by__isnull=True)
        if data.get("start"):
            qs=qs.filter(created_at__date__gte=data["start"])
        if data.get("end"):
            qs=qs.filter(created_at__date__lte=data["end"])
        qs=qs.order_by("created_at","pk") if data.get("sort")=="oldest" else qs.order_by("-created_at","-pk")
    else:
        qs=qs.none()
    page=_page(request,qs)
    selected=None
    raw=request.GET.get("message","")
    if raw.isascii() and raw.isdigit() and len(raw)<19:
        selected=qs.filter(pk=int(raw)).first()
    if selected is None and page.object_list:
        selected=page.object_list[0]
    params={key:request.GET[key] for key in form.fields if request.GET.get(key)}
    return render(request,"platform_admin/inquiries.html",{
        "page":page,"filter_form":form,"inquiry":selected,"statuses":ContactInquiry.Status.choices,
        "filter_query":urlencode(params),"message_query":urlencode({**params,"page":page.number}),
        "filtered":bool(params),"status":request.GET.get("status",""),
        "topic":request.GET.get("topic",""),"handler":request.GET.get("handler",""),
    })


@platform_required
@require_http_methods(["GET", "POST"])
def public_inquiry_detail(request, inquiry_id):
    def return_to_message():
        if request.POST.get("inbox") == "1":
            return redirect("platform_admin:inquiries") if not inquiry_id else redirect(reverse("platform_admin:inquiries")+"?message="+str(inquiry_id))
        return redirect("platform_admin:inquiry_detail", inquiry_id=inquiry_id)
    if request.method == "POST":
        status = (request.POST.get("status") or "").strip()
        note = (request.POST.get("internal_note") or "").strip()
        if status not in ContactInquiry.Status.values or len(note) > 3000:
            messages.error(request, "وضعیت یا یادداشت معتبر نیست.")
            return return_to_message()
        if status == ContactInquiry.Status.CLOSED and not note:
            messages.error(request, "برای بستن پیام، نتیجه پیگیری را در یادداشت داخلی ثبت کنید.")
            return return_to_message()
        with transaction.atomic():
            inquiry = get_object_or_404(ContactInquiry.objects.select_for_update(), pk=inquiry_id)
            inquiry.status = status
            inquiry.internal_note = note
            inquiry.handled_by = request.user
            inquiry.save(update_fields=["status", "internal_note", "handled_by", "updated_at"])
            _audit(
                request, AuditLog.Action.UPDATE, "public_inquiry", inquiry.pk,
                "وضعیت پیگیری پیام عمومی به‌روزرسانی شد",
            )
        messages.success(request, "وضعیت پیام ثبت شد.")
        return return_to_message()
    inquiry = get_object_or_404(ContactInquiry.objects.select_related("handled_by"), pk=inquiry_id)
    return render(request, "platform_admin/inquiry_detail.html", {
        "inquiry": inquiry, "statuses": ContactInquiry.Status.choices,
    })
