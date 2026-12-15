"""Read-only management projections, not a second accounting ledger."""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.commissions.models import CommissionEntry, CommissionSettlement
from apps.dashboard.role_services import appointment_payment_summary
from apps.expenses.models import Expense
from apps.finance.models import Payment, SalonDebtPayment
from apps.finance.services import open_debts_summary
from apps.packages.models import CustomerPackage, PackageSessionUse


def _total(qs, field):
    return int(qs.aggregate(value=Sum(field))["value"] or 0)


def _chart(receipts, expenses, first, last, *, refunds=None):
    """Actual daily/weekly buckets on a shared zero-based scale."""
    days = max(1, (last - first).days + 1)
    period = max(1, (days + 6) // 7)
    incoming = dict(receipts.order_by().annotate(
        day=TruncDate("created_at", tzinfo=timezone.get_current_timezone())
    ).values("day").annotate(value=Sum("paid_amount_toman")).values_list("day", "value"))
    outgoing = dict(expenses.order_by().values("expense_date").annotate(
        value=Sum("amount_toman")).values_list("expense_date", "value"))
    returned = {} if refunds is None else dict(refunds.order_by().annotate(
        day=TruncDate("created_at", tzinfo=timezone.get_current_timezone())
    ).values("day").annotate(value=Sum("amount_toman")).values_list("day", "value"))
    rows = []
    for offset in range(0, days, period):
        day = first + timedelta(days=offset)
        end = min(last, day + timedelta(days=period - 1))
        rows.append({"day": day, "end": end,
            "received": sum(incoming.get(day + timedelta(days=i), 0) for i in range((end-day).days+1)),
            "expense": sum(outgoing.get(day + timedelta(days=i), 0) for i in range((end-day).days+1))})
    for row in rows:
        row["refunded"] = sum(returned.get(row["day"] + timedelta(days=i), 0) for i in range((row["end"] - row["day"]).days + 1))
        row["net_received"] = row["received"] - row["refunded"]
    peak = max([1] + [max(r["received"], r["expense"], r["refunded"]) for r in rows])
    for index, row in enumerate(rows):
        row["x"] = round(200 if len(rows) == 1 else 15 + index * 370 / (len(rows)-1), 2)
        row["received_y"] = round(120 - max(0, row["received"]) * 102 / peak, 2)
        row["refund_y"] = round(120 - row["refunded"] * 102 / peak, 2)
        row["expense_y"] = round(120 - max(0, row["expense"]) * 102 / peak, 2)
    def points(key):
        return " ".join(f"{row['x']},{row[key]}" for row in rows)
    return {"rows": rows, "peak": peak, "received_points": points("received_y"),
            "expense_points": points("expense_y"), "refund_points": points("refund_y"),
            "received_area": f"{rows[0]['x']},120 {points('received_y')} {rows[-1]['x']},120",
            "has_data": any(r["received"] or r["expense"] or r["refunded"] for r in rows)}


def finance_dashboard(salon, range_ctx, *, include_current_balances=True):
    start, end = range_ctx["start_dt"], range_ctx["end_dt"]
    first, last = range_ctx["start_date"], range_ctx["end_date"]
    receipts = Payment.scoped(salon).filter(
        created_at__gte=start, created_at__lt=end, paid_amount_toman__gt=0
    ).exclude(status=Payment.Status.REFUNDED)
    expenses = Expense.scoped(salon).filter(expense_date__range=(first, last))
    completed = Appointment.scoped(salon).filter(status=Appointment.Status.COMPLETED).filter(
        Q(completed_at__gte=start, completed_at__lt=end) |
        Q(completed_at__isnull=True, start_at__gte=start, start_at__lt=end)
    ).select_related("service", "customer").prefetch_related("payments__refunds")
    package_uses = {u.appointment_id: u for u in PackageSessionUse.scoped(salon).filter(
        appointment__in=completed.values("pk"), customer_package__salon=salon,
        reversed_at__isnull=True,
    ).select_related("customer_package")}
    earned = 0
    service_rows = defaultdict(lambda: {"revenue": 0, "commission": 0, "count": 0, "scheduled_seconds": 0, "timed_count": 0, "timed_revenue": 0, "timed_contribution": 0})
    completed_ids = []
    by_service = {}
    timed_ids = set()
    for appt in completed:
        completed_ids.append(appt.pk)
        by_service[appt.pk] = appt.service_id
        row = service_rows[appt.service_id]
        row["name"] = appt.service.name
        row["count"] += 1
        use = package_uses.get(appt.pk)
        if use:
            # Recognize the prepaid value per redeemed session, not the face price again.
            package = use.customer_package
            value = max(0, int(package.price_paid_toman)) // max(1, package.sessions_total)
        else:
            discount = sum(max(0, p.discount_toman) for p in appt.payments.all()
                           if p.salon_id == salon.pk and p.customer_id == appt.customer_id
                           and p.status != Payment.Status.REFUNDED)
            value = max(0, int(appt.price_toman) - discount)
        seconds = int((appt.end_at - appt.start_at).total_seconds())
        if seconds > 0:
            timed_ids.add(appt.pk)
            row["scheduled_seconds"] += seconds
            row["timed_count"] += 1
            row["timed_revenue"] += value
            row["timed_contribution"] += value
        row["revenue"] += value
        earned += value
    commission = 0
    for entry in CommissionEntry.scoped(salon).filter(
        appointment_id__in=completed_ids
    ).exclude(status=CommissionEntry.Status.VOID):
        amount = int(entry.commission_amount_toman)
        commission += amount
        service_rows[by_service[entry.appointment_id]]["commission"] += amount
        if entry.appointment_id in timed_ids:
            service_rows[by_service[entry.appointment_id]]["timed_contribution"] -= amount
    from apps.finance.models import MaterialCost, ProductSale, ProductReturn
    material_visits = defaultdict(set)
    priced_material_totals = defaultdict(int)
    for row in service_rows.values(): row["materials"]=0
    for cost in MaterialCost.scoped(salon).filter(appointment_id__in=completed_ids, movement__salon=salon, movement__item__salon=salon):
        if cost.unit_cost_toman > 0:
            material_visits[by_service[cost.appointment_id]].add(cost.appointment_id)
            priced_material_totals[by_service[cost.appointment_id]] += cost.cost_toman
        service_rows[by_service[cost.appointment_id]]["materials"]+=cost.cost_toman
        if cost.appointment_id in timed_ids:
            service_rows[by_service[cost.appointment_id]]["timed_contribution"] -= cost.cost_toman
    for service_id, row in service_rows.items():
        row["material_recorded_count"] = len(material_visits[service_id])
        row["material_unrecorded_count"] = row["count"] - row["material_recorded_count"]
        row["material_coverage_percent"] = round(row["material_recorded_count"] * 100 / row["count"], 1)
        row["after_materials"] = row["revenue"] - row["materials"]
        row["material_cost_share"] = round(row["materials"] * 100 / row["revenue"], 1) if row["revenue"] > 0 else None
        row["average_recorded_material_cost"] = round(priced_material_totals[service_id] / row["material_recorded_count"]) if row["material_recorded_count"] else None
        row["contribution"] = row["revenue"] - row["commission"] - row["materials"]
        row["average_revenue"] = row["revenue"] // row["count"]
        row["contribution_margin"] = round(row["contribution"] * 100 / row["revenue"], 1) if row["revenue"] > 0 else None
        seconds = row["scheduled_seconds"]
        row["revenue_per_hour"] = round(row["timed_revenue"] * 3600 / seconds) if seconds else None
        row["contribution_per_hour"] = round(row["timed_contribution"] * 3600 / seconds) if seconds else None
    material_total=_total(MaterialCost.scoped(salon).filter(created_at__gte=start,created_at__lt=end),"cost_toman")
    product_sales=ProductSale.scoped(salon).filter(created_at__gte=start,created_at__lt=end)
    product_returns=ProductReturn.scoped(salon).filter(created_at__gte=start,created_at__lt=end)
    product_revenue=_total(product_sales,"revenue_toman")-_total(product_returns,"sale__revenue_toman")
    product_cost=_total(product_sales,"cost_toman")-_total(product_returns,"sale__cost_toman")
    inventory_purchases=_total(expenses.filter(category=Expense.Category.INVENTORY_PURCHASE),"amount_toman")
    expenses_total = _total(expenses, "amount_toman")
    received = _total(receipts, "paid_amount_toman")
    from apps.finance.ledger import refund_total
    refunded = refund_total(salon,start,end)
    method_totals = dict(receipts.order_by().values("method").annotate(
        total=Sum("paid_amount_toman")).values_list("method", "total"))
    methods = [{"name": label, "amount": int(method_totals.get(key, 0)),
                "percent": round(int(method_totals.get(key, 0)) * 100 / received, 1) if received else 0}
               for key, label in Payment.Method.choices]
    # Open receivables are current balances of completed non-package appointments.
    # Future bookings and unused prepaid sessions are not debts.
    receivables = []
    staff_rows = []
    debt = {"total_balance": 0, "open_debts": []}
    if include_current_balances:
        owing = Appointment.scoped(salon).filter(status=Appointment.Status.COMPLETED,
            package_use__isnull=True).select_related("customer", "service").prefetch_related("payments__refunds")
        for appt in owing:
            balance = appointment_payment_summary(appt)["owed_toman"]
            if balance:
                receivables.append({"appointment": appt, "amount": balance})
        receivables.sort(key=lambda row: row["appointment"].start_at)
        debt = open_debts_summary(salon)
        staff_due = defaultdict(int)
        staff_names = {}
        for entry in CommissionEntry.scoped(salon).filter(status=CommissionEntry.Status.RECOGNIZED).select_related("staff"):
            staff_due[entry.staff_id] += int(entry.commission_amount_toman) - int(entry.settled_amount_toman)
            staff_names[entry.staff_id] = entry.staff.full_display_name
        staff_rows = sorted([{"name": staff_names[key], "amount": amount, "staff_id": key}
                             for key, amount in staff_due.items() if amount > 0], key=lambda row: -row["amount"])
    from apps.salons.models import SupportSalary, SupportSalaryPayment
    support_due = 0
    if include_current_balances:
        support_periods = SupportSalary.objects.filter(member__salon=salon, period__lte=timezone.localdate()).prefetch_related("payments")
        support_due = sum(max(0, p.amount_toman - sum(x.amount_toman for x in p.payments.all())) for p in support_periods)
    support_paid = _total(SupportSalaryPayment.objects.filter(salary__member__salon=salon,created_at__gte=start,created_at__lt=end),"amount_toman")
    package_sales = _total(CustomerPackage.scoped(salon).filter(
        purchased_at__gte=start, purchased_at__lt=end), "price_paid_toman")
    paid_commissions = _total(CommissionSettlement.scoped(salon).filter(
        settled_at__gte=start, settled_at__lt=end), "amount_toman")
    paid_debt = _total(SalonDebtPayment.scoped(salon).filter(
        created_at__gte=start, created_at__lt=end), "amount_toman")
    from apps.finance.models import StaffPeriod, StaffPeriodPayment, RecurringExpense
    periods=StaffPeriod.scoped(salon).filter(month__range=(first,last))
    salary_total=_total(periods.filter(kind="salary"),"amount_toman")
    rent_total=_total(periods.filter(kind="rent"),"amount_toman")
    from apps.staff.models import GuestVisitObligation
    guest_obligations = GuestVisitObligation.scoped(salon).filter(visit__day__range=(first,last))
    guest_fixed = _total(guest_obligations.filter(kind="fixed"),"amount_toman")
    guest_rent = _total(guest_obligations.filter(kind="rent"),"amount_toman")
    rent_total += guest_rent
    total_earned=earned+rent_total+product_revenue
    general_expenses=expenses_total-inventory_purchases
    specialist_cost=commission+salary_total+guest_fixed
    other_cost=general_expenses+material_total+product_cost
    mix=[{"name":"خدمات سالن","amount":earned},{"name":"فروش محصولات","amount":product_revenue},{"name":"اجاره جایگاه","amount":rent_total}]
    mix_valid=total_earned>0 and all(row["amount"]>=0 for row in mix)
    for row in mix:
        row["percent"]=round(row["amount"]*100/total_earned,1) if mix_valid else 0
    from apps.salons.entitlements import entitlements_for
    solo = entitlements_for(salon).is_solo
    from apps.finance.models import Refund
    chart_refunds = Refund.scoped(salon).filter(created_at__gte=start, created_at__lt=end) if solo else None
    return {
        "solo_finance": solo,
        "service_material_total": sum(row["materials"] for row in service_rows.values()),
        "service_material_recorded_count": sum(row["material_recorded_count"] for row in service_rows.values()),
        "service_completed_count": len(completed_ids),
        "service_negative_contribution_count": sum(row["contribution"] < 0 for row in service_rows.values()),
        "show_staff_cost": not solo or bool(specialist_cost or staff_rows or paid_commissions),
        "total_earned":total_earned,"general_expenses":general_expenses,"specialist_cost":specialist_cost,"other_cost":other_cost,
        "revenue_mix":mix,"revenue_mix_valid":mix_valid,
        "revenue_cut1":round(earned*100/total_earned,2) if mix_valid else 0,
        "revenue_cut2":round((earned+product_revenue)*100/total_earned,2) if mix_valid else 0,
        "support_due":support_due,"support_paid":support_paid,"salary_total":salary_total,"rent_total":rent_total,"guest_fixed":guest_fixed,"guest_rent":guest_rent,
        "product_revenue":product_revenue,"product_cost":product_cost,"material_total":material_total,"inventory_purchases":inventory_purchases,
        "recurring_due":RecurringExpense.scoped(salon).filter(is_active=True,next_due__lte=timezone.localdate()).count(),
        "received": received, "refunded": refunded, "net_received": received-refunded, "earned": earned, "expenses": expenses_total, "commission": commission,
        "operating_estimate":total_earned-other_cost-specialist_cost,
        "receipt_count": receipts.count(), "methods": methods,
        "method_cut1": round(method_totals.get("cash", 0) * 100 / received, 2) if received else 0,
        "method_cut2": round((method_totals.get("cash", 0) + method_totals.get("card", 0)) * 100 / received, 2) if received else 0,
        "package_sales": package_sales,
        "paid_commissions": paid_commissions, "paid_debt": paid_debt,
        "receivable_total": sum(row["amount"] for row in receivables),
        "receivables": receivables[:30], "all_receivables": receivables, "receivable_count": len(receivables),
        "debt_total": debt["total_balance"], "debts": debt["open_debts"][:4],
        "staff_due_total": sum(row["amount"] for row in staff_rows), "staff_due": staff_rows[:5], "all_staff_due": staff_rows,
        "recent_expenses": expenses.order_by("-expense_date", "-pk")[:4],
        "service_rows": sorted(service_rows.values(), key=lambda row: -row["revenue"]),
        "chart": _chart(receipts, expenses, first, last, refunds=chart_refunds),
    }
