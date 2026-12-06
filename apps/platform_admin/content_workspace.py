"""Read-only editorial command center with explicitly scoped imported search data."""
from datetime import timedelta
from urllib.parse import urlencode
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import EditorialPlan, SEOKeyword, SEOReportRow
from apps.platform_admin.seo_workspace import ISSUES, audit_queryset, published_plan_rule
from apps.website.models import BlogPost
from apps.platform_admin.google_reporting import TOTAL, property_for, status


def workspace_context(params, *, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    raw = params.get("days", "30")
    days = int(raw) if raw in ("7", "30", "90") else 30
    start = today - timedelta(days=days - 1)
    def url(name, suffix=""):
        return reverse("platform_admin:" + name) + suffix
    gsc = reverse("platform_admin:seo_metrics", args=["gsc"])
    ga4 = reverse("platform_admin:seo_metrics", args=["ga4"])
    reports = SEOReportRow.objects.filter(source="gsc", day__lte=today)
    properties = list(reports.order_by("property_key").values_list("property_key", flat=True).distinct())
    prop = property_for("gsc") or params.get("property", "")[:200]
    if prop not in properties and not property_for("gsc"):
        prop = properties[0] if len(properties) == 1 else ""
    scoped = reports.filter(property_key=prop) if prop else reports.none()
    paths = list(scoped.order_by("path").values_list("path", flat=True).distinct())
    path = params.get("path", "")[:500]
    if path not in paths:
        path = TOTAL if TOTAL in paths else paths[0] if len(paths) == 1 else ""
    scoped = scoped.filter(path=path) if path else scoped.none()
    latest = scoped.order_by("-day").values_list("day", flat=True).first()
    rows = list(scoped.filter(day__gte=start).order_by("day"))
    clicks = sum(row.visits for row in rows) if rows else None
    impressions = sum(row.impressions for row in rows) if rows and all(row.impressions is not None for row in rows) else None
    position = None
    if impressions and all(row.position is not None or not row.impressions for row in rows):
        position = round(sum((row.position or 0) * row.impressions for row in rows) / impressions, 2)
    ctr = round(100 * clicks / impressions, 2) if impressions else None
    # Keep missing dates missing. Draw lines only between consecutive observed dates.
    series = []
    for label, field, color in (("کلیک", "visits", "#93645f"), ("نمایش", "impressions", "#648575"), ("نرخ کلیک", "ctr", "#a17a43"), ("میانگین رتبه", "position", "#82758e")):
        values = []
        for row in rows:
            value = (100 * row.visits / row.impressions if row.impressions else None) if field == "ctr" else getattr(row, field)
            if value is not None:
                values.append((row.day, float(value)))
        maximum = max((v for _, v in values), default=0) or 1
        points, lines = [], []
        for day, value in values:
            x = 16 + (day - start).days * 308 / max(days - 1, 1)
            y = 16 + (value / maximum if field == "position" else 1 - value / maximum) * 100
            point = {"x": round(x, 2), "y": round(y, 2), "day": day, "value": round(value, 2)}
            if points and day - points[-1]["day"] == timedelta(days=1):
                lines.append({"a": points[-1], "b": point})
            points.append(point)
        series.append({"key": field, "label": label, "color": color, "points": points, "lines": lines, "maximum": round(maximum, 2)})
    plans = EditorialPlan.objects.exclude(published_plan_rule(now))
    published = BlogPost.published_qs().count()
    ready = plans.filter(status="ready").count()
    actions = [("برنامه‌های انتشار عقب‌افتاده", plans.filter(scheduled_on__lt=today).count(), "calendar-clock", url("seo_plans", "?window=overdue"))]
    for key, (label, rule) in ISSUES.items():
        actions.append((label, audit_queryset().filter(rule).count(), "file-search", url("seo_audit", "?issue=" + key)))
    actions.append(("فرصت‌های محتوایی ثبت‌شده", SEOKeyword.objects.filter(status="idea").count(), "lightbulb", url("seo_keywords", "?status=idea")))
    groups = [
        ("تحلیل و گزارش سئو", "chart-line", [("داشبورد سئو", url("seo_dashboard")), ("سرچ کنسول", gsc), ("گوگل آنالیتیکس", ga4)]),
        ("مدیریت محتوا", "newspaper", [("مدیریت مقالات", url("articles")), ("تقویم محتوا", url("seo_plans")), ("رسانه‌ها و تصاویر", url("seo_audit", "?issue=cover"))]),
        ("استراتژی و رشد", "target", [("کلمات کلیدی", url("seo_keywords")), ("تحلیل رقبا", url("seo_competitors")), ("فرصت محتوایی", url("seo_keywords", "?status=idea"))]),
        ("بهینه‌سازی و تبدیل", "settings", [("سلامت فنی سئو", url("seo_technical")), ("صفحات فرود", url("seo_landings")), ("تبدیل محتوا", url("seo_conversions"))]),
    ]
    report_url = gsc + ("?" + urlencode({"property": prop}) if prop else "")
    return {"days": days, "periods": (7, 30, 90), "start": start, "today": today,
            "properties": properties, "paths": paths, "property": prop, "path": path, "latest": latest,
            "connection": status("gsc"), "coverage": len(rows), "series": series, "ctr": ctr, "gsc_url": gsc,
            "kpis": [("کلیک ارگانیک ثبت‌شده", clicks, "mouse-pointer-click", report_url, "مسیر انتخاب‌شده"),
                     ("نمایش ثبت‌شده گوگل", impressions, "eye", report_url, "مسیر انتخاب‌شده"),
                     ("میانگین رتبه ثبت‌شده", position, "chart-line", report_url, "وزن‌دهی بر اساس نمایش"),
                     ("صفحات ایندکس‌شده", None, "file-check", url("seo_technical"), "داده ایندکس موجود نیست"),
                     ("مقالات منتشرشده", published, "newspaper", url("articles"), "کل مقالات عمومی"),
                     ("آماده انتشار", ready, "calendar-clock", url("seo_plans"), "برنامه تحریریه")],
            "pipeline": [(label, plans.filter(status=key).count()) for key, label in EditorialPlan._meta.get_field("status").choices],
            "actions": [a for a in actions if a[1]], "groups": groups, "dashboard_url": url("seo_dashboard")}
