"""Release readiness overview; never perform deployment or expose check output."""
from django.conf import settings
from django.utils import timezone
from apps.platform_admin.operations_center import health_snapshot
from apps.core.management.commands.release_check import release_findings, production_host_findings


def readiness_context():
    snapshot = health_snapshot()
    groups = []

    def group(title, icon, rows):
        groups.append({"title": title, "icon": icon, "rows": rows})

    def row(key, title, state, advice):
        return {"key": key, "title": title, "state": state, "advice": advice}

    def probe(index, key, advice):
        item = snapshot["checks"][index]
        state = {"ok": "ok", "warn": "pending", "failed": "pending"}.get(item["state"], "unknown")
        return row(key, item["label"], state, advice)

    def config(key, title, value, advice):
        return row(key, title, "ok" if value else "pending", advice)

    def unknown(key, title, advice):
        return row(key, title, "unknown", advice)

    group("زیرساخت و استقرار", "server", [
        probe(0, "db", "اتصال ساده دیتابیس؛ جزئیات در سلامت عملیاتی."),
        probe(1, "migrations", "برنامه مهاجرت و پشتیبان را پیش از اجرای migrate بررسی کنید."),
        probe(2, "static", "فایل‌های جمع‌آوری‌شده انتشار را بررسی کنید."),
        config("production", "پیکربندی تولید", settings.SETTINGS_MODULE == "config.settings.production", "تنظیمات production را در محیط مقصد بررسی کنید."),
    ])
    try:
        gate_ok = not release_findings()
        gate = config("gate", "دروازه فنی انتشار", gate_ok, "دستور release_check را در محیط مقصد اجرا کنید؛ خروجی خام برای حفاظت اطلاعات اینجا نمایش داده نمی‌شود.")
    except Exception:
        gate = unknown("gate", "دروازه فنی انتشار", "اجرای بررسی کامل موفق نبود؛ release_check را در محیط مقصد بررسی کنید.")
    group("امنیت و حفاظت اطلاعات", "shield-check", [
        config("hosts", "دامنه‌ها و سیاست HTTPS", not production_host_findings(), "دامنه‌های مجاز، مبداهای HTTPS و کوکی‌های امن را بررسی کنید."),
        probe(3, "debug", "DEBUG باید در انتشار غیرفعال باشد."),
        gate,
        unknown("isolation", "آزمون جداسازی اطلاعات سالن‌ها", "نتیجه معتبر تست جداسازی داده‌ها برای نسخه مقصد لازم است."),
    ])
    group("سرویس‌های ارتباطی", "messages-square", [
        config("sms", "تنظیم ارائه‌دهنده پیامک", bool(getattr(settings, "BEAUTYOS_KAVENEGAR_API_KEY", "")), "وجود کلید فقط پیکربندی را تایید می‌کند."),
        unknown("sms_test", "آزمون ارسال واقعی", "ارسال آزمایشی مجاز و نتیجه تحویل را جداگانه ثبت کنید."),
        unknown("email", "آزمون سرویس ایمیل", "تحویل ایمیل را در محیط مقصد بررسی کنید."),
        unknown("automation", "آزمون ارسال خودکار", "صف پردازش و رضایت مخاطب را بررسی کنید؛ فعال بودن پرچم کافی نیست."),
    ])
    group("پرداخت و اشتراک‌ها", "credit-card", [
        unknown("gateway", "اتصال واقعی درگاه", "اتصال درگاه در محیط مقصد نیازمند آزمون معتبر است."),
        unknown("transaction", "آزمون تراکنش", "پرداخت موفق و ناموفق را آزمایش کنید."),
        unknown("subscription", "فعال‌سازی اشتراک", "فعال‌سازی بعد از تایید پرداخت را بررسی کنید."),
        unknown("callback", "بازگشت از پرداخت", "اعتبارسنجی بازگشت و جلوگیری از ثبت تکراری را آزمایش کنید."),
    ])
    group("آمادگی محصول", "layout-grid", [
        unknown(key, title, "تست پذیرش این بخش برای نسخه مقصد لازم است.")
        for key, title in (("central", "پنل مرکزی"), ("salon", "پنل سالن"), ("booking", "رزرو آنلاین"), ("mobile", "نمای موبایل"))
    ])
    group("پشتیبان‌گیری و نگهداری", "database-backup", [
        unknown(key, title, advice) for key, title, advice in (
            ("backup", "پشتیبان‌گیری دیتابیس", "وجود پرونده بکاپ به تنهایی موفقیت آن را اثبات نمی‌کند."),
            ("restore", "آزمون بازیابی", "بازیابی آزمایشی در محیط مستقل را تایید کنید."),
            ("monitor", "مانیتورینگ سرویس‌ها", "پایش خارجی و هشدارها را آزمایش کنید."),
            ("errors", "ثبت و پایش خطاها", "دریافت هشدار خطا را بدون افشای داده حساس بررسی کنید."),
        )
    ])
    rows = [item for section in groups for item in section["rows"]]
    summary = {state: sum(item["state"] == state for item in rows) for state in ("ok", "pending", "unknown")}
    return {"groups": groups, "rows": rows, "summary": summary, "total": len(rows),
            "progress": round(100 * summary["ok"] / len(rows)), "checked_at": timezone.now()}
