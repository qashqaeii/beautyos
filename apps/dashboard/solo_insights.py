"""Read-only appointment performance projection; booked prices are not cash or profit."""
from datetime import timedelta

from django.db import models
from django.db.models import Count, Sum, Q
from django.db.models.functions import ExtractHour
from django.utils import timezone

from apps.appointments.models import Appointment


def appointment_insights(*, salon, start, end):
    """Aggregate a bounded, timezone-aware half-open interval for one salon."""
    if timezone.is_naive(start) or timezone.is_naive(end):
        raise ValueError("Timezone-aware bounds required")
    if not timedelta(0) < end - start <= timedelta(days=366):
        raise ValueError("Interval must be positive and at most 366 days")
    qs = Appointment.scoped(salon).filter(
        start_at__gte=start, start_at__lt=end,
        customer__salon=salon, staff__salon=salon, service__salon=salon,
    ).order_by()
    completed = qs.filter(status=Appointment.Status.COMPLETED)
    totals = qs.aggregate(
        scheduled=Count("pk"),
        completed=Count("pk", filter=Q(status=Appointment.Status.COMPLETED)),
        cancelled=Count("pk", filter=Q(status=Appointment.Status.CANCELLED)),
        no_show=Count("pk", filter=Q(status=Appointment.Status.NO_SHOW)),
        completed_booked_value=Sum("price_toman", filter=Q(status=Appointment.Status.COMPLETED)),
    )
    totals["completed_booked_value"] = int(totals["completed_booked_value"] or 0)
    services = list(completed.values("service_id", "service__name").annotate(
        visits=Count("pk"), booked_value=Sum("price_toman"),
    ).order_by("-booked_value", "service_id"))
    hours = list(completed.annotate(hour=ExtractHour("start_at", tzinfo=timezone.get_current_timezone()))
        .values("hour").annotate(visits=Count("pk"), booked_value=Sum("price_toman")).order_by("hour"))
    return {"totals": totals, "services": services, "hours": hours}


def financial_insights(*, salon, first, last):
    """Reuse the financial dashboard projection for equal-length local date ranges.

    The operating estimate is not a cash balance or audited net profit.
    Receivables are current balances, not historical snapshots.
    """
    from datetime import date, datetime
    from apps.dashboard.role_services import day_bounds
    from apps.finance.dashboard import finance_dashboard

    if any(not isinstance(day, date) or isinstance(day, datetime) for day in (first, last)):
        raise ValueError("Local calendar dates required")
    days = (last - first).days + 1
    if not 1 <= days <= 366 or last > timezone.localdate():
        raise ValueError("Use a past or current interval of at most 366 days")

    def project(a, b, *, include_current_balances=True):
        start, _ = day_bounds(a)
        _, end = day_bounds(b)
        return finance_dashboard(salon, {
            "start_dt": start, "end_dt": end,
            "start_date": a, "end_date": b,
        }, include_current_balances=include_current_balances)

    previous_first = first - timedelta(days=days)
    previous_last = first - timedelta(days=1)
    current = project(first, last)
    previous = project(previous_first, previous_last, include_current_balances=False)
    fields = (
        "received", "refunded", "net_received", "earned", "total_earned",
        "general_expenses", "material_total", "specialist_cost", "product_cost",
        "inventory_purchases", "guest_fixed", "guest_rent", "operating_estimate",
    )
    metrics = {key: {"current": current[key], "previous": previous[key],
                     "difference": current[key] - previous[key]}
               for key in fields}
    for metric in metrics.values():
        baseline = metric["previous"]
        metric["change_percent"] = (
            round(metric["difference"] * 100 / baseline, 1) if baseline > 0 else None
        )
    return {
        "first": first, "last": last,
        "previous_first": previous_first, "previous_last": previous_last,
        "metrics": metrics,
        "service_contribution": current["service_rows"],
        "current_receivables": current["receivable_total"],
        "current_staff_due": current["staff_due_total"],
        "chart": current["chart"],
        "includes_partial_today": last == timezone.localdate(),
    }


def customer_insights(*, salon, as_of=None, limit=25):
    """Current follow-up candidates, using distinct completed visit days.

    Thresholds are heuristics, not predicted churn probabilities. A future
    booking suppresses a follow-up suggestion, not the historical segment.
    """
    from datetime import date, datetime
    from math import ceil
    from statistics import median
    from collections import Counter
    from django.db.models.functions import TruncDate
    from apps.customers.models import Customer
    from apps.dashboard.role_services import day_bounds

    today = timezone.localdate()
    as_of = today if as_of is None else as_of
    if not isinstance(as_of, date) or isinstance(as_of, datetime) or as_of != today:
        raise ValueError("Customer insights describe the current local date only")
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100")
    tz = timezone.get_current_timezone()
    _, end = day_bounds(as_of)
    now = timezone.now()
    customers = Customer.scoped(salon).filter(is_deleted=False).order_by("pk")
    appointments = Appointment.scoped(salon).filter(
        customer__salon=salon, customer__is_deleted=False,
        staff__salon=salon, service__salon=salon,
    ).order_by()
    # One year is a bounded observation window, not lifetime visit history.
    first = as_of - timedelta(days=365)
    start, _ = day_bounds(first)
    days = appointments.filter(
        status=Appointment.Status.COMPLETED, start_at__gte=start,
        start_at__lt=end, start_at__lte=now,
    ).annotate(day=TruncDate("start_at", tzinfo=tz)).values_list("customer_id", "day").distinct().order_by("customer_id", "day")
    history = {}
    for customer_id, day in days.iterator(chunk_size=2000):
        history.setdefault(customer_id, []).append(day)
    upcoming = set(appointments.filter(
        start_at__gte=now, status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
    ).values_list("customer_id", flat=True).distinct())
    counts = Counter({key: 0 for key in ("no_recent_history", "one_visit", "returning", "loyal", "overdue", "long_overdue")})
    candidates = []
    loyal = []
    intervals = []
    visited = 0
    repeat = 0
    for customer in customers.values("pk", "full_name", "marketing_consent").iterator(chunk_size=1000):
        visits = history.get(customer["pk"], [])
        n = len(visits)
        if not n:
            counts["no_recent_history"] += 1
            continue
        visited += 1
        repeat += n >= 2
        elapsed = (as_of - visits[-1]).days
        gaps = [(b - a).days for a, b in zip(visits, visits[1:])]
        intervals.extend(gaps)
        cadence = max(7, ceil(median(gaps))) if len(gaps) >= 2 else None
        # Require three distinct visit days before personalizing the interval.
        due = max(14, cadence) if cadence is not None else 60
        if elapsed >= max(90, due * 3):
            segment = "long_overdue"
        elif elapsed >= max(30, ceil(due * 1.5)):
            segment = "overdue"
        elif n >= 3:
            segment = "loyal"
        elif n == 2:
            segment = "returning"
        else:
            segment = "one_visit"
        counts[segment] += 1
        row = {
            "customer_id": customer["pk"], "name": customer["full_name"],
            "visit_days": n, "last_visit": visits[-1], "days_since_visit": elapsed,
            "cadence_days": cadence, "segment": segment,
            "next_suggested_day": visits[-1] + timedelta(days=due),
            "has_upcoming_booking": customer["pk"] in upcoming,
            "marketing_consent": customer["marketing_consent"],
        }
        if segment == "loyal":
            loyal.append(row)
        if segment in ("overdue", "long_overdue") and not row["has_upcoming_booking"]:
            candidates.append(row)
    candidates.sort(key=lambda row: (row["segment"] != "long_overdue", -row["days_since_visit"], row["customer_id"]))
    loyal.sort(key=lambda row: (-row["visit_days"], row["days_since_visit"], row["customer_id"]))
    return {
        "as_of": as_of, "observation_start": first,
        "segments": dict(counts), "visited_customers": visited,
        "repeat_customers": repeat,
        "repeat_rate": round(100 * repeat / visited, 1) if visited else None,
        "median_visit_gap_days": median(intervals) if intervals else None,
        "follow_up_count": len(candidates), "follow_up_candidates": candidates[:limit],
        "loyal_customers": loyal[:limit],
    }


def capacity_insights(*, salon, staff_id, first, last):
    """Estimate owner capacity from current weekly hours, not historical shifts.

    Past unused time is not bookable. Future gaps are candidate intervals,
    not guaranteed service slots. Overlapping appointments count only once.
    """
    from datetime import date, datetime, timezone as utc_timezone
    from apps.dashboard.role_services import day_bounds
    from apps.salons.models import SalonMembership, SalonWorkHours
    from apps.staff.models import StaffProfile, StaffWorkHours, StaffTimeOff

    if any(not isinstance(d, date) or isinstance(d, datetime) for d in (first, last)):
        raise ValueError("Local dates required")
    count = (last - first).days + 1
    if not 1 <= count <= 92:
        raise ValueError("Capacity interval must be 1 to 92 days")
    staff = StaffProfile.scoped(salon).filter(
        pk=staff_id, membership__salon=salon, membership__role=SalonMembership.Role.OWNER,
        membership__is_active=True, is_active=True, is_bookable=True, is_deleted=False,
        guest__isnull=True,
    ).first()
    if staff is None:
        raise ValueError("Active owner provider required")
    hours = {h.weekday: h for h in StaffWorkHours.scoped(salon).filter(staff=staff)}
    opening = {h.weekday: h for h in SalonWorkHours.objects.filter(salon=salon)}
    leaves = list(StaffTimeOff.scoped(salon).filter(
        staff=staff, start_date__lte=last, end_date__gte=first
    ).values_list("start_date", "end_date"))
    start, _ = day_bounds(first)
    _, end = day_bounds(last)
    tz = timezone.get_current_timezone()
    now = timezone.now()
    today = timezone.localdate()
    busy_status = [Appointment.Status.PENDING, Appointment.Status.CONFIRMED,
                   Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED]
    bookings = list(Appointment.scoped(salon).filter(
        staff=staff, customer__salon=salon, service__salon=salon,
        start_at__lt=end, end_at__gt=start, status__in=busy_status,
    ).values("start_at", "end_at", "status", "price_toman"))

    def seconds(a, b):
        return max(0, (b.astimezone(utc_timezone.utc) - a.astimezone(utc_timezone.utc)).total_seconds())

    def union(intervals):
        merged = []
        for a, b in sorted(intervals):
            if b <= a:
                continue
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
            else:
                merged.append((a, b))
        return merged

    rows = []
    for offset in range(count):
        day = first + timedelta(days=offset)
        weekday = (day.weekday() + 2) % 7
        shift, shop = hours.get(weekday), opening.get(weekday)
        closed = (not shift or shift.is_closed or (opening and not shop)
                  or (shop and shop.is_closed) or any(a <= day <= b for a,b in leaves))
        row = {"day": day, "weekday": weekday, "capacity_minutes": 0,
               "occupied_minutes": 0, "completed_minutes": 0,
               "future_free_minutes": 0, "future_gaps": [],
               "completed_booked_value": 0, "utilization_percent": None,
               "booked_value_per_capacity_hour": None}
        day_start, day_end = day_bounds(day)
        row["completed_booked_value"] = sum(a["price_toman"] for a in bookings
            if a["status"] == Appointment.Status.COMPLETED and day_start <= a["start_at"] < day_end)
        if not closed:
            begin = max(shift.start_time, shop.start_time) if shop else shift.start_time
            finish = min(shift.end_time, shop.end_time) if shop else shift.end_time
            a = timezone.make_aware(datetime.combine(day, begin), tz)
            b = timezone.make_aware(datetime.combine(day, finish), tz)
            if a < b:
                relevant = [x for x in bookings if x["start_at"] < b and x["end_at"] > a]
                occupied = union((max(a,x["start_at"]), min(b,x["end_at"])) for x in relevant)
                completed = union((max(a,x["start_at"]), min(b,x["end_at"])) for x in relevant
                                  if x["status"] == Appointment.Status.COMPLETED)
                row["capacity_minutes"] = int(seconds(a,b)//60)
                row["occupied_minutes"] = int(sum(seconds(x,y) for x,y in occupied)//60)
                row["completed_minutes"] = int(sum(seconds(x,y) for x,y in completed)//60)
                cursor = max(a, now)
                for x,y in occupied:
                    if cursor >= b:
                        break
                    if x > cursor:
                        row["future_gaps"].append((cursor,x))
                    cursor = max(cursor,y)
                if cursor < b:
                    row["future_gaps"].append((cursor,b))
                row["future_free_minutes"] = int(sum(seconds(x,y) for x,y in row["future_gaps"])//60)
                if row["capacity_minutes"]:
                    row["utilization_percent"] = round(100*row["occupied_minutes"]/row["capacity_minutes"],1)
                    row["booked_value_per_capacity_hour"] = round(60*row["completed_booked_value"]/row["capacity_minutes"])
        rows.append(row)
    totals = {key: sum(row[key] for row in rows) for key in (
        "capacity_minutes", "occupied_minutes", "completed_minutes",
        "future_free_minutes", "completed_booked_value")}
    totals["utilization_percent"] = round(100*totals["occupied_minutes"]/totals["capacity_minutes"],1) if totals["capacity_minutes"] else None
    historical = [r for r in rows if r["day"] < today and r["capacity_minutes"]]
    return {"days": rows, "totals": totals,
            "schedule_basis": "current_weekly_hours",
            "busiest_days": sorted(historical, key=lambda r: (-r["utilization_percent"],r["day"]))[:5],
            "quietest_days": sorted(historical, key=lambda r: (r["utilization_percent"],r["day"]))[:5],
            "future_capacity_days": sorted((r for r in rows if r["future_free_minutes"]),
                                          key=lambda r: (-r["future_free_minutes"],r["day"]))[:5]}


def guest_insights(*, salon, first, last):
    """Visit-cohort analysis. Settlement balances are current, not as-of period end.

    Booked service value is not earned revenue or profit. Rental-mode service
    value is shown separately and is not added to rental income.
    """
    from datetime import date, datetime
    from apps.staff.models import GuestVisit, GuestVisitObligation, GuestVisitPayment
    from apps.commissions.models import CommissionEntry
    from apps.finance.models import MaterialCost

    if any(not isinstance(d, date) or isinstance(d, datetime) for d in (first, last)):
        raise ValueError("Local dates required")
    if not 1 <= (last-first).days+1 <= 366 or last > timezone.localdate():
        raise ValueError("Use a past or current interval of at most 366 days")
    visits = GuestVisit.scoped(salon).filter(
        guest__salon=salon, day__range=(first,last), cancelled=False
    ).select_related("guest").order_by("day","pk")
    keys = ("presence_count", "scheduled_minutes", "completed_services",
            "booked_service_value", "material_cost", "commission_cost",
            "fixed_obligation", "rent_obligation", "fixed_paid", "rent_received",
            "unconfirmed_fixed_or_rent", "missing_commission_count")
    modes = {mode: dict.fromkeys(keys, 0) for mode in ("percent","fixed","rent")}
    guests = {}
    rows = {}
    for visit in visits.iterator(chunk_size=1000):
        row = dict.fromkeys(keys, 0)
        row.update(visit_id=visit.pk, guest_id=visit.guest_id, name=visit.guest.name,
                   active=visit.guest.is_active, mode=visit.mode, day=visit.day)
        row["presence_count"] = 1
        row["scheduled_minutes"] = int((datetime.combine(visit.day,visit.end_time) -
                                        datetime.combine(visit.day,visit.start_time)).total_seconds()//60)
        row["unconfirmed_fixed_or_rent"] = int(visit.mode in ("fixed","rent"))
        rows[visit.pk] = row

    appointments = Appointment.scoped(salon).filter(
        guest_visit_id__in=rows, guest_visit__guest_id=models.F("staff__guest_id"),
        staff__salon=salon, customer__salon=salon, service__salon=salon,
        status=Appointment.Status.COMPLETED,
    ).order_by()
    appointment_rows = dict(appointments.values_list("pk","guest_visit_id"))
    for item in appointments.values("guest_visit_id").annotate(
        count=Count("pk"), value=Sum("price_toman")
    ):
        row = rows[item["guest_visit_id"]]
        row["completed_services"] = item["count"]
        row["booked_service_value"] = int(item["value"] or 0)
        row["missing_commission_count"] = item["count"]
    for entry in CommissionEntry.scoped(salon).filter(
        appointment_id__in=appointment_rows, staff_id=models.F("appointment__staff_id")
    ).exclude(status=CommissionEntry.Status.VOID).values("appointment_id","commission_amount_toman"):
        row = rows[appointment_rows[entry["appointment_id"]]]
        row["commission_cost"] += entry["commission_amount_toman"]
        row["missing_commission_count"] -= 1
    for item in MaterialCost.scoped(salon).filter(
        appointment_id__in=appointment_rows
    ).values("appointment_id").annotate(value=Sum("cost_toman")):
        rows[appointment_rows[item["appointment_id"]]]["material_cost"] += int(item["value"] or 0)
    obligations = GuestVisitObligation.scoped(salon).filter(
        visit_id__in=rows, kind=models.F("visit__mode")
    )
    paid = dict(GuestVisitPayment.scoped(salon).filter(
        obligation__in=obligations
    ).order_by().values("obligation_id").annotate(value=Sum("amount_toman")).values_list("obligation_id","value"))
    for obligation in obligations:
        row = rows[obligation.visit_id]
        row[obligation.kind+"_obligation"] = obligation.amount_toman
        row["fixed_paid" if obligation.kind == "fixed" else "rent_received"] = int(paid.get(obligation.pk,0))
        row["unconfirmed_fixed_or_rent"] = 0

    for row in rows.values():
        group = guests.setdefault(row["guest_id"], {
            **dict.fromkeys(keys,0), "guest_id":row["guest_id"], "name":row["name"], "active":row["active"],
        })
        for key in keys:
            group[key] += row[key]
            modes[row["mode"]][key] += row[key]

    def finish(row):
        row["fixed_due"] = row["fixed_obligation"] - row["fixed_paid"]
        row["rent_due"] = row["rent_obligation"] - row["rent_received"]
        row["booked_value_per_presence_hour"] = (
            round(60*row["booked_service_value"]/row["scheduled_minutes"])
            if row["scheduled_minutes"] else None
        )
        return row
    return {
        "first":first, "last":last, "balance_basis":"current_visit_cohort",
        "guests": sorted((finish(r) for r in guests.values()), key=lambda r:(-r["completed_services"],r["guest_id"])),
        "modes": {mode:finish(row) for mode,row in modes.items()},
        "visits": [finish(row) for row in rows.values()],
    }


def revenue_forecast(*, salon, as_of=None):
    """Weekday-matched empirical net receipt scenarios, not a profit forecast.

    Uses eight complete weeks ending yesterday. Scenario bounds are empirical
    quartiles, not calibrated prediction intervals. Future bookings are separate.
    """
    from datetime import date, datetime
    from statistics import median
    from django.db.models.functions import TruncDate
    from apps.dashboard.role_services import day_bounds
    from apps.finance.models import Payment, Refund

    today = timezone.localdate()
    as_of = today if as_of is None else as_of
    if not isinstance(as_of, date) or isinstance(as_of, datetime) or as_of != today:
        raise ValueError("Forecast is for the current local date")
    first = today - timedelta(days=56)
    start, _ = day_bounds(first)
    end, _ = day_bounds(today)
    tz = timezone.get_current_timezone()

    def daily(qs, field):
        return dict(qs.order_by().annotate(day=TruncDate("created_at", tzinfo=tz))
                    .values("day").annotate(total=Sum(field)).values_list("day","total"))

    receipts = daily(Payment.scoped(salon).filter(
        customer__salon=salon, created_at__gte=start, created_at__lt=end,
        paid_amount_toman__gt=0,
    ).exclude(status=Payment.Status.REFUNDED), "paid_amount_toman")
    refunds = daily(Refund.scoped(salon).filter(
        payment__salon=salon, payment__customer__salon=salon,
        created_at__gte=start, created_at__lt=end,
    ), "amount_toman")
    values = []
    by_weekday = {i: [] for i in range(7)}
    for offset in range(56):
        day = first + timedelta(days=offset)
        amount = int(receipts.get(day,0)) - int(refunds.get(day,0))
        values.append(amount)
        by_weekday[day.weekday()].append(amount)
    receipt_days = sum(v > 0 for v in receipts.values())
    observed_weeks = len({(day-first).days//7 for day, amount in receipts.items() if amount > 0})
    sufficient = receipt_days >= 12 and observed_weeks >= 4
    support = "limited" if not sufficient else "moderate" if receipt_days < 28 or observed_weeks < 7 else "substantial"

    def scenario(samples):
        ordered = sorted(samples)
        return {"conservative": round(median(ordered[:4])),
                "baseline": round(median(ordered)),
                "optimistic": round(median(ordered[4:]))}

    future = Appointment.scoped(salon).filter(
        customer__salon=salon, staff__salon=salon, service__salon=salon,
        start_at__gte=end, status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED],
    )
    horizons = []
    for length in (7,30):
        stop, _ = day_bounds(today+timedelta(days=length+1))
        tomorrow, _ = day_bounds(today+timedelta(days=1))
        bookings = future.filter(start_at__gte=tomorrow,start_at__lt=stop)
        scheduled = bookings.aggregate(count=Count("pk"),value=Sum("price_toman"))
        forecasts = None
        if sufficient:
            forecasts = dict.fromkeys(("conservative","baseline","optimistic"),0)
            for offset in range(1,length+1):
                estimate = scenario(by_weekday[(today+timedelta(days=offset)).weekday()])
                for key in forecasts:
                    forecasts[key] += estimate[key]
        horizons.append({"days":length,"first":today+timedelta(days=1),
                         "last":today+timedelta(days=length),
                         "net_receipt_scenarios":forecasts,
                         "future_booking_count":scheduled["count"],
                         "future_booked_value":int(scheduled["value"] or 0)})
    recent, previous = sum(values[-28:]), sum(values[:28])
    return {"observation_start":first,"observation_end":today-timedelta(days=1),
            "receipt_days":receipt_days,"observed_weeks":observed_weeks,
            "data_support":support,"sufficient_history":sufficient,
            "recent_net_receipts":recent,"previous_net_receipts":previous,
            "trend_percent":round(100*(recent-previous)/previous,1) if sufficient and previous>0 else None,
            "horizons":horizons,"basis":"recorded_customer_net_receipts"}


def business_advice(*, customers, financial, capacity, guests, forecast, limit=8):
    """Pure deterministic recommendations from same-salon projections.

    Callers must build all inputs for the authenticated owner's salon.
    No messages, bookings, price changes or other mutations are performed.
    Thresholds are conservative product heuristics, not causal findings.
    """
    if not isinstance(limit, int) or not 1 <= limit <= 20:
        raise ValueError("Limit must be between 1 and 20")
    actions = []

    def add(code, priority, title, description, destination, evidence):
        actions.append(dict(code=code, priority=priority, title=title,
                            description=description, destination=destination, evidence=evidence))

    candidates = customers["follow_up_candidates"]
    consented = [row for row in candidates if row["marketing_consent"] and not row["has_upcoming_booking"]]
    if consented:
        add("customer_followup", 2, "پیگیری مشتریان دیرکرده",
            "سوابق مشتریان دارای رضایت بازاریابی را مرور کنید و در صورت مناسب بودن پیام شخصی ارسال کنید.",
            "customers", {"eligible_in_sample": len(consented), "customer_ids": [r["customer_id"] for r in consented[:5]]})

    metrics = financial["metrics"]
    net = metrics["net_received"]
    cost = metrics["general_expenses"]
    # Compare completed periods only; partial today can distort comparisons.
    if not financial.get("includes_partial_today", True):
        if net["previous"] > 0 and net["change_percent"] is not None and net["change_percent"] <= -15:
            add("receipt_decline", 1, "بررسی کاهش دریافتی",
                "دریافتی خالص نسبت به بازه هم‌طول قبل کاهش یافته است؛ ابتدا رزروها، استردادها و مطالبات را بررسی کنید.",
                "finance", {"change_percent": net["change_percent"], "difference": net["difference"]})
        if cost["previous"] > 0 and cost["change_percent"] is not None and cost["change_percent"] >= 20:
            add("expense_increase", 2, "بررسی افزایش هزینه‌های جاری",
                "اقلام هزینه را مرور کنید؛ افزایش هزینه لزوماً به معنی کاهش بهره‌وری نیست.",
                "finance", {"change_percent": cost["change_percent"], "difference": cost["difference"]})
    if financial["current_receivables"] > 0:
        add("receivables", 2, "مرور مطالبات مشتریان",
            "مانده خدمات انجام‌شده را بررسی و موارد قابل وصول را پیگیری کنید.",
            "finance", {"amount_toman": financial["current_receivables"]})
    weak = [r for r in financial["service_contribution"] if r["count"] >= 3 and r["contribution"] < 0]
    if weak:
        add("service_cost_review", 1, "بازبینی هزینه و قیمت خدمات",
            "برخی خدمات با هزینه مستقیم ثبت‌شده بیشتر از درآمد شناسایی‌شده ارائه شده‌اند؛ قیمت و ثبت هزینه را بررسی کنید.",
            "services", {"services": [{"name": r["name"], "contribution": r["contribution"]} for r in sorted(weak,key=lambda r:r["contribution"])[:3]]})

    dense = [r for r in capacity["busiest_days"] if r["utilization_percent"] >= 85]
    if len(dense) >= 3:
        add("capacity_review", 3, "بررسی ظرفیت روزهای پرتراکم",
            "چند روز تاریخی ظرفیت بالایی داشته‌اند؛ قبل از افزایش ساعت کاری، تقاضای واقعی و زمان استراحت را بررسی کنید.",
            "calendar", {"days": [r["day"] for r in dense], "schedule_basis": capacity["schedule_basis"]})
    gaps = [r for r in capacity["future_capacity_days"] if r["future_free_minutes"] >= 120]
    if gaps:
        add("fill_capacity", 3, "استفاده از ظرفیت آزاد آینده",
            "بازه‌های آزاد را با مدت خدمات تطبیق دهید؛ این بازه‌ها تضمین رزرو نیستند.",
            "calendar", {"days": [{"day":r["day"],"minutes":r["future_free_minutes"]} for r in gaps[:3]]})

    pending = sum(r["unconfirmed_fixed_or_rent"] for r in guests["guests"])
    if pending:
        add("guest_obligation_review", 1, "بررسی تعهدات همکاری مهمان",
            "حضورهای ثبت‌شده بدون تعهد تأییدشده را مرور کنید؛ فقط پس از پایان حضور و تأیید انجام همکاری سند مالی ثبت شود.",
            "guest_finance", {"count":pending})
    recurring = [r for r in guests["guests"] if r["active"] and r["presence_count"] >= 3
                 and r["completed_services"] >= 3 and not r["missing_commission_count"]
                 and not r["unconfirmed_fixed_or_rent"]]
    if recurring:
        add("guest_review", 3, "ارزیابی همکاری مجدد",
            "سوابق همکاران دارای چند حضور را بررسی کنید؛ ارزش خدمات به تنهایی اثبات سودآوری نیست.",
            "guests", {"guest_ids":[r["guest_id"] for r in recurring[:5]]})
    if not forecast["sufficient_history"]:
        add("forecast_data", 4, "تکمیل سابقه مالی",
            "ثبت منظم دریافتی و استرداد به قابل استفاده شدن پیش‌بینی کمک می‌کند.",
            "finance", {"receipt_days":forecast["receipt_days"], "observed_weeks":forecast["observed_weeks"]})

    actions.sort(key=lambda r:(r["priority"],r["code"]))
    return {"actions":actions[:limit], "total_actions":len(actions), "basis":"rule_based_review"}
