"""Read-only monthly comparison for Solo financial reporting."""
from datetime import timedelta

from django.utils import timezone

from apps.core.utils.dates import jalali_month_bounds, jalali_range_label
from apps.dashboard.role_services import day_bounds
from apps.finance.dashboard import finance_dashboard


def monthly_review(salon, selected_day, *, today=None):
    """Compare completed months, or equal elapsed days for the current month."""
    today = today or timezone.localdate()
    first, last = jalali_month_bounds(selected_day)
    if first > today:
        return None
    prev_first, prev_last = jalali_month_bounds(first - timedelta(days=1))
    partial = last >= today
    if partial:
        # Use completed days only, avoiding a partial day versus a full day.
        days = min((today - first).days, (prev_last - prev_first).days + 1)
        if days <= 0:
            return None
        last = first + timedelta(days=days - 1)
        prev_last = prev_first + timedelta(days=days - 1)

    def projection(start_date, end_date):
        start_dt, _ = day_bounds(start_date)
        _, end_dt = day_bounds(end_date)
        return finance_dashboard(salon, {
            "start_dt": start_dt, "end_dt": end_dt,
            "start_date": start_date, "end_date": end_date,
        }, include_current_balances=False)

    current = projection(first, last)
    previous = projection(prev_first, prev_last)
    metrics = (
        ("درآمد تحقق‌یافته", "total_earned"),
        ("خالص دریافتی مشتریان", "net_received"),
        ("هزینه عملیاتی", "operating_cost"),
        ("سود عملیاتی برآوردی", "operating_estimate"),
    )
    for data in (current, previous):
        data["operating_cost"] = data["other_cost"] + data["specialist_cost"]
    rows = []
    for label, key in metrics:
        now, before = current[key], previous[key]
        rows.append({
            "label": label, "current": now, "previous": before,
            "difference": now - before,
            # Negative or zero baselines do not yield an intuitive growth rate.
            "percent": round((now - before) * 100 / before, 1) if before > 0 else None,
        })
    return {
        "current_label": jalali_range_label(first, last),
        "previous_label": jalali_range_label(prev_first, prev_last),
        "partial": partial, "rows": rows,
    }
