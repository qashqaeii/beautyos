"""Owner-only read-only Solo business intelligence workspace."""
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe

from apps.core.utils.dates import jalali_month_bounds
from apps.dashboard.role_services import day_bounds
from apps.dashboard.solo_insights import (
    appointment_insights, financial_insights, customer_insights,
    capacity_insights, guest_insights, revenue_forecast, business_advice,
)
from apps.salons.decorators import salon_required
from apps.salons.entitlements import entitlements_for
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile


@salon_required
@require_safe
def solo_insights(request):
    membership = request.membership
    salon = request.salon
    if not membership or not membership.is_active or membership.salon_id != salon.pk or membership.role != SalonMembership.Role.OWNER or not entitlements_for(salon).is_solo:
        raise PermissionDenied
    return render(request, "dashboard/solo_insights.html", solo_insights_context(request))


def solo_insights_context(request):
    membership = request.membership
    salon = request.salon
    today = timezone.localdate()
    last = today - timedelta(days=1)
    period = request.GET.get("period", "30")
    if period not in ("7","30","month"):
        period = "30"
    first = jalali_month_bounds(last)[0] if period == "month" else last-timedelta(days=int(period)-1)
    start, _ = day_bounds(first)
    _, end = day_bounds(last)
    performance = appointment_insights(salon=salon,start=start,end=end)
    financial = financial_insights(salon=salon,first=first,last=last)
    customers = customer_insights(salon=salon)
    guests = guest_insights(salon=salon,first=first,last=last)
    forecast = revenue_forecast(salon=salon)
    profile = StaffProfile.scoped(salon).filter(membership=membership,guest__isnull=True,
        is_active=True,is_bookable=True,is_deleted=False).first()
    capacity = capacity_insights(salon=salon,staff_id=profile.pk,first=first,last=today+timedelta(days=7)) if profile else {
        "busiest_days":[], "future_capacity_days":[], "schedule_basis":"current_weekly_hours",
    }
    advice = business_advice(customers=customers,financial=financial,capacity=capacity,guests=guests,forecast=forecast)
    destinations = {"customers":"customers:list","finance":"finance:overview",
        "services":"services:list","calendar":"appointments:calendar",
        "guest_finance":"staff:guest_finances","guests":"staff:guests"}
    for action in advice["actions"]:
        action["url"] = reverse(destinations[action["destination"]])
    labels = {"no_recent_history":"بدون مراجعه اخیر","one_visit":"تک‌مراجعه‌ای","returning":"بازگشتی",
              "loyal":"وفادار","overdue":"دیرکرده","long_overdue":"غیبت طولانی"}
    segments = [{"label":label,"count":customers["segments"][key]} for key,label in labels.items()]
    segment_total = sum(row["count"] for row in segments)
    for row in segments:
        row["percent"] = round(100 * row["count"] / segment_total) if segment_total else 0
    finance_labels = {"received":"دریافتی ناخالص","refunded":"استرداد","net_received":"دریافتی خالص",
        "general_expenses":"هزینه جاری","material_total":"مواد مصرفی","specialist_cost":"هزینه همکاری",
        "guest_rent":"اجاره شناسایی‌شده مهمان","operating_estimate":"سود عملیاتی تخمینی"}
    finance_rows = [{"label":label,"metric":financial["metrics"][key]} for key,label in finance_labels.items()]
    periods = [("7","۷ روز اخیر"),("30","۳۰ روز اخیر"),("month","ماه شمسی تا دیروز")]
    return {
        "periods":periods,"finance_rows":finance_rows,"has_customer_segments":segment_total > 0,
        "period":period,"first":first,"last":last,"performance":performance,
        "financial":financial,"customers":customers,"segments":segments,
        "capacity":capacity,"capacity_ready":bool(profile),"guests":guests,
        "forecast":forecast,"advice":advice,
    }
