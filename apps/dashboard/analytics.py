"""Read-only, tenant-scoped daily overview analytics."""
from datetime import datetime, timedelta

from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.core.utils.dates import to_jalali
from apps.customers.models import Customer
from apps.dashboard.role_services import OCCUPYING_STATUSES, day_bounds
from apps.finance.models import Payment
from apps.salons.models import SalonWorkHours
from apps.staff.models import StaffProfile, StaffTimeOff, StaffWorkHours
from apps.salons.permissions_policy import P_CUSTOMER_VIEW, P_FINANCE_REPORTS, P_STAFF_MANAGE, has_permission


STATUS_COLORS = {
    "pending": "#C79A57", "confirmed": "#9D726E", "checked_in": "#B58D89",
    "completed": "#769B82", "cancelled": "#B96E6C", "no_show": "#9A8B85",
}


def _revenue(salon, day, days):
    first = day - timedelta(days=days - 1)
    start, _ = day_bounds(first)
    _, end = day_bounds(day)
    records = (
        Payment.scoped(salon)
        .filter(created_at__gte=start, created_at__lt=end, paid_amount_toman__gt=0)
        .exclude(status=Payment.Status.REFUNDED)
        .order_by()
        .annotate(local_day=TruncDate("created_at", tzinfo=timezone.get_current_timezone()))
        .values("local_day")
        .annotate(amount=Sum("paid_amount_toman"))
    )
    by_day = {r["local_day"]: int(r["amount"] or 0) for r in records}
    rows = [{"day": first + timedelta(days=i), "amount": by_day.get(first + timedelta(days=i), 0)}
            for i in range(days)]
    max_amount = max((r["amount"] for r in rows), default=0)
    scale = max(max_amount, 1)
    for i, row in enumerate(rows):
        row["x"] = round(12 + 576 * i / max(days - 1, 1), 2)
        row["y"] = round(150 - 126 * row["amount"] / scale, 2)
        row["label"] = to_jalali(row["day"])[5:]
        row["label_position"] = round(row["x"] / 6, 3)
    points = " ".join(f'{r["x"]},{r["y"]}' for r in rows)
    return {
        "rows": rows, "labels": rows if days == 7 else [rows[i] for i in (0, 7, 14, 21, 29)],
        "points": points, "area": f"12,150 {points} 588,150",
        "total": sum(r["amount"] for r in rows), "maximum": max_amount,
    }


def _scheduled_capacity(salon, day):
    """Booked share of configured bookable shifts, not physical attendance."""
    weekday = (day.weekday() + 2) % 7
    ids = list(StaffProfile.scoped(salon).filter(is_active=True, is_deleted=False, is_bookable=True).values_list("pk", flat=True))
    salon_hours = SalonWorkHours.objects.filter(salon=salon)
    opening = salon_hours.filter(weekday=weekday).first()
    if (opening is None and salon_hours.exists()) or (opening and opening.is_closed):
        return {"scheduled": 0, "total_staff": len(ids), "percent": None}
    leave = set(StaffTimeOff.objects.filter(salon=salon, staff_id__in=ids, start_date__lte=day, end_date__gte=day).values_list("staff_id", flat=True))
    tz = timezone.get_current_timezone()
    windows = {}
    for hours in StaffWorkHours.objects.filter(salon=salon, staff_id__in=ids, weekday=weekday, is_closed=False):
        if hours.staff_id in leave:
            continue
        a = max(hours.start_time, opening.start_time) if opening else hours.start_time
        b = min(hours.end_time, opening.end_time) if opening else hours.end_time
        if a < b:
            windows[hours.staff_id] = (timezone.make_aware(datetime.combine(day,a),tz), timezone.make_aware(datetime.combine(day,b),tz))
    start, end = day_bounds(day)
    intervals = {key: [] for key in windows}
    for key,a,b in Appointment.scoped(salon).filter(staff_id__in=list(windows), status__in=OCCUPYING_STATUSES, start_at__lt=end, end_at__gt=start).values_list("staff_id","start_at","end_at"):
        lower, upper = windows[key]
        a,b = max(a,lower),min(b,upper)
        if a < b:
            intervals[key].append((a,b))
    total = sum((b-a).total_seconds() for a,b in windows.values())
    booked = 0
    for spans in intervals.values():
        last = None
        for a,b in sorted(spans):
            if last is None or a >= last:
                booked += (b-a).total_seconds()
            elif b > last:
                booked += (b-last).total_seconds()
            last = b if last is None else max(last,b)
    return {"scheduled": len(windows), "total_staff": len(ids), "percent": round(100*booked/total) if total else None}


def overview_analytics(salon, membership, day, trend_days=7):
    start, end = day_bounds(day)
    daily = Appointment.scoped(salon).filter(start_at__gte=start, start_at__lt=end)
    counts = {r["status"]: r["count"] for r in daily.order_by().values("status").annotate(count=Count("pk"))}
    statuses = [{"label": label, "count": counts.get(code, 0), "color": STATUS_COLORS[code]}
                for code, label in Appointment.Status.choices]
    total = sum(r["count"] for r in statuses)
    cursor, stops = 0, []
    for row in statuses:
        if row["count"] and total:
            finish = cursor + row["count"]
            stops.append(f'{row["color"]} {cursor / total * 100:.4f}% {finish / total * 100:.4f}%')
            cursor = finish
    result = {
        "statuses": statuses, "status_total": total, "completed_count": counts.get(Appointment.Status.COMPLETED, 0),
        "capacity": None,
        "status_gradient": ", ".join(stops) if stops else "#E9D8D2 0% 100%",
        "revenue": None, "customers": None, "staff": None, "staff_visible": False,
    }
    if has_permission(membership, P_FINANCE_REPORTS):
        result["revenue"] = _revenue(salon, day, 30 if trend_days == 30 else 7)
    if has_permission(membership, P_CUSTOMER_VIEW):
        customers = Customer.scoped(salon).filter(is_deleted=False)
        stats = customers.filter(created_at__lt=end).aggregate(
            new=Count("pk", filter=Q(created_at__gte=start)),
        )
        completed = daily.filter(status=Appointment.Status.COMPLETED, customer__salon=salon, customer__is_deleted=False)
        prior = Appointment.scoped(salon).filter(
            status=Appointment.Status.COMPLETED, start_at__lt=start, customer_id=OuterRef("customer_id"),
        )
        stats["returning"] = completed.annotate(visited_before=Exists(prior)).filter(visited_before=True).values("customer_id").distinct().count()
        stats["visited"] = completed.values("customer_id").distinct().count()
        result["customers"] = stats
    if has_permission(membership, P_STAFF_MANAGE) or has_permission(membership, P_FINANCE_REPORTS):
        rows = list(daily.filter(status=Appointment.Status.COMPLETED, staff__salon=salon)
                    .order_by().values("staff_id", "staff__display_name", "staff__title")
                    .annotate(count=Count("pk")).order_by("-count", "staff_id")[:5])
        top = max((r["count"] for r in rows), default=1)
        result["staff"] = [
            {"name": r["staff__display_name"], "title": r["staff__title"], "count": r["count"], "percent": r["count"] * 100 // top}
            for r in rows
        ]
        result["staff_visible"] = True
        result["capacity"] = _scheduled_capacity(salon, day)
    if result["staff"] and has_permission(membership, P_FINANCE_REPORTS):
        receipts = Payment.scoped(salon).filter(
            created_at__gte=start, created_at__lt=end, paid_amount_toman__gt=0,
            appointment__salon=salon, appointment__status=Appointment.Status.COMPLETED,
            appointment__staff_id__in=[r["staff_id"] for r in rows],
        ).exclude(status=Payment.Status.REFUNDED).order_by().values("appointment__staff_id").annotate(amount=Sum("paid_amount_toman"))
        amounts = {r["appointment__staff_id"]: r["amount"] for r in receipts}
        for item,row in zip(result["staff"],rows):
            item["received"] = amounts.get(row["staff_id"],0)
        result["staff_receipts_visible"] = True
    return result
