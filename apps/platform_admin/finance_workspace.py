"""Read-only platform financial command center; reuse the finance ledger services."""
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.saas_finance import finance_metrics, dashboard_details
from apps.platform_admin.platform_budget import budget_controls
from apps.platform_admin.models import PlatformSubscriptionOrder


def workspace_context(*, days=30, now=None):
    now = now or timezone.now()
    data = finance_metrics(days=days, now=now)
    details = dashboard_details(days=days, now=now, data=data)
    def url(route, suffix=""):
        return reverse("platform_admin:" + route) + suffix

    financial = url("saas_finance", f"?days={days}")
    subs = url("subscriptions")
    budget = url("platform_budget")
    expenses = url("platform_expenses", f"?days={days}")
    schedules = url("expense_schedules")
    refunds = url("platform_refunds", f"?days={days}")
    health = data["health"]
    kpis = [
        ("خالص دریافتی", data["net_receipts"], "wallet", financial + "&tab=revenue", "تومان · پس از بازپرداخت"),
        ("هزینه ثبت‌شده", data["costs"]["total"], "receipt-text", expenses, "تومان"),
        ("خالص جریان نقدی ثبت‌شده", data["net_recorded_cash"], "chart-no-axes-combined", financial + "#cash-flow", "تومان · نه سود حسابداری"),
        ("اشتراک معتبر زمانی", health["valid_active"], "credit-card", subs + "?tab=subscriptions&scope=active", "وضعیت فعلی"),
        ("انقضا تا ۷ روز", health["expiring_soon"], "calendar-clock", subs + "?tab=subscriptions&scope=expiring", "وضعیت فعلی"),
        ("برآورد ارزش ماهانه MRR", data["mrr"], "repeat", financial + "&tab=revenue#recurring", "تومان · برآورد فعلی"),
    ]
    pending = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.PENDING, created_at__lte=now).count()
    actions = [
        ("اشتراک‌های نزدیک انقضا", health["expiring_soon"], "calendar-clock", subs + "?tab=subscriptions&scope=expiring"),
        ("سفارش‌های در انتظار پرداخت", pending, "receipt", subs + "?tab=orders&order_status=pending"),
        ("هزینه‌های دوره‌ای موعد رسیده", details["overdue_count"], "calendar-days", schedules),
    ]
    alerts = budget_controls(details["budget_report"])["alerts"]
    groups = [
        ("درآمد و اشتراک‌ها", "credit-card", [
            ("اشتراک‌ها و پلن‌ها", subs + "?tab=plans"),
            ("سفارش‌ها و پرداخت‌ها", subs + "?tab=orders"),
            ("تمدید اشتراک‌ها", subs + "?tab=renewals")]),
        ("مدیریت هزینه‌ها", "receipt-text", [
            ("دفتر هزینه پلتفرم", expenses),
            ("هزینه‌های دوره‌ای", schedules),
            ("دفتر بازپرداخت‌ها", refunds)]),
        ("تحلیل مالی", "chart-no-axes-combined", [
            ("داشبورد مالی و جریان نقدی", financial),
            ("درآمد تکرارشونده MRR / ARR", financial + "&tab=revenue"),
            ("اقتصاد مشتری CAC / LTV", financial + "&tab=economics")]),
        ("برنامه‌ریزی مالی", "target", [
            ("بودجه و پیش‌بینی مالی", budget)]),
    ]
    return {
        "days": days, "periods": (7, 30, 90), "kpis": kpis,
        "actions": [row for row in actions if row[1]],
        "budget_alerts": alerts, "budget_url": budget,
        "groups": groups, "finance_url": financial,
        "trend": details["trend"], "axes": details["axes"],
        "income_line": details["income_line"], "expense_line": details["expense_line"],
        "refund_line": details["refund_line"],
        "has_trend": any(p["income"] or p["expense"] or p["refund"] for p in details["trend"]),
        "coverage": data["covered"], "missing": data["missing"],
    }
