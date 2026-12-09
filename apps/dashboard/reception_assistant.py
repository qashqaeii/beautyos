"""Deterministic reception assistant: recommendations only, no external API."""
from django.urls import reverse

CHECKLIST = (
    ("opening", "شروع روز کاری", (
        ("appointments", "بررسی نوبت‌های امروز"),
        ("confirmations", "بررسی نوبت‌های تأیید نشده"),
        ("staff", "بررسی برنامه و مرخصی متخصصان"),
        ("requests", "بررسی درخواست‌ها و پیگیری‌ها"),
    )),
    ("closing", "پایان روز کاری", (
        ("tomorrow", "بررسی نوبت‌های فردا"),
        ("receivables", "بررسی خدمات تسویه نشده"),
        ("handover", "انتقال کارهای باقی‌مانده به مسئول بعدی"),
        ("cash", "بررسی و تطبیق صندوق روزانه"),
    )),
)


def recommendations(*, stats, staff_rows, opportunities, cash, followup_count, due_leads, rebook_rows):
    rows = []
    def add(priority, title, description, url, count):
        if count:
            rows.append(dict(priority=priority, title=title, description=description, url=url, count=count))
    desk = reverse("reception:desk")
    add(1, "بررسی تأخیر متخصصان", "زمان برنامه‌ریزی‌شده خدمت گذشته است؛ نوبت بعدی را بررسی کنید.", desk, sum(r["overdue"] for r in staff_rows))
    add(1, "رسیدگی به مشتریان منتظر", "ورود ثبت شده ولی خدمت شروع نشده است.", desk, stats["waiting"])
    if cash:
        add(1, "بررسی تغییرات پس از بستن صندوق", "دریافتی یا استرداد پس از تطبیق روزانه تغییر کرده است.", reverse("finance:cash_close"), int(cash["changed_after_close"]))
        add(2, "پیگیری تسویه", "خدمات تکمیل‌شده امروز دارای مانده پرداخت هستند.", desk, cash["outstanding"])
    add(2, "تأیید نوبت‌ها", "با مشتریان دارای نوبت تأیید نشده هماهنگ کنید.", desk, stats["pending"])
    add(2, "جایگزینی ظرفیت", "نوبت لغوشده با متقاضی متناسب در لیست انتظار.", "#reception-opportunities-title", sum(bool(r["candidates"]) for r in opportunities))
    add(3, "پیگیری درخواست‌های جدید", "تاریخ پیگیری درخواست‌ها فرا رسیده است.", reverse("dashboard:reception_leads"), due_leads)
    add(3, "بازگشت مشتری", "پیگیری‌های سررسیدشده بدون نوبت آینده.", reverse("retention:queue"), followup_count)
    add(3, "هماهنگی مراجعه بعدی", "نمونه مشتریان امروز بدون نوبت آینده.", "#rebook-title", len(rebook_rows))
    return sorted(rows, key=lambda row: row["priority"])[:6]
