"""Editorial workspace; search performance belongs exclusively to the SEO dashboard."""
from datetime import timedelta
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import EditorialPlan, SEOKeyword
from apps.platform_admin.seo_workspace import ISSUES, audit_queryset, published_plan_rule
from apps.website.models import BlogPost


def workspace_context(params, *, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    def url(name, suffix=""):
        return reverse("platform_admin:" + name) + suffix
    plans = EditorialPlan.objects.exclude(published_plan_rule(now))
    upcoming = plans.filter(scheduled_on__range=(today, today + timedelta(days=6)))
    published = BlogPost.published_qs().count()
    drafts = BlogPost.objects.filter(status="draft").count()
    ready = plans.filter(status="ready").count()
    actions = [("برنامه‌های انتشار عقب‌افتاده", plans.filter(scheduled_on__lt=today).count(), "calendar-clock", url("seo_plans", "?window=overdue"))]
    for key, (label, rule) in ISSUES.items():
        actions.append((label, audit_queryset().filter(rule).count(), "file-search", url("seo_audit", "?issue=" + key)))
    actions.append(("فرصت‌های محتوایی ثبت‌شده", SEOKeyword.objects.filter(status="idea").count(), "lightbulb", url("seo_keywords", "?status=idea")))
    return {
        "kpis": [("مقالات منتشرشده", published, "newspaper", url("articles"), "مقالات عمومی"),
                 ("پیش‌نویس‌ها", drafts, "file-text", url("articles"), "مقالات در انتظار تکمیل"),
                 ("برنامه انتشار ۷ روز آینده", upcoming.count(), "calendar-days", url("seo_plans", "?window=week"), "برنامه‌های منتشرنشده"),
                 ("آماده انتشار", ready, "circle-check", url("seo_plans"), "برنامه تحریریه")],
        "pipeline": [(label, plans.filter(status=key).count()) for key, label in EditorialPlan._meta.get_field("status").choices],
        "upcoming": upcoming.order_by("scheduled_on", "pk")[:5],
        "actions": [a for a in actions if a[1]],
        "groups": [
            ("مدیریت مقالات", "newspaper", [("فهرست مقالات", url("articles")), ("ممیزی محتوا", url("seo_audit"))]),
            ("برنامه‌ریزی و رسانه", "calendar-days", [("تقویم محتوا", url("seo_plans")), ("رسانه‌ها و تصاویر", url("seo_audit", "?issue=cover"))]),
            ("استراتژی محتوا", "target", [("کلمات کلیدی", url("seo_keywords")), ("فرصت محتوایی", url("seo_keywords", "?status=idea")), ("صفحات فرود", url("seo_landings"))]),
            ("تحلیل عملکرد", "chart-line", [("داشبورد سئو", url("seo_dashboard")), ("تحلیل رقبا", url("seo_competitors")), ("تبدیل محتوا", url("seo_conversions"))]),
        ],
    }
