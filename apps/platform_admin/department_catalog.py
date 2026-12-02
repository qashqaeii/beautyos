"""Capability inventory: only implemented destinations are exposed as active."""
from django.urls import reverse

# Each row is (title, existing URL name or None, optional suffix).
DEPARTMENTS = (
    ("command", "مرکز فرماندهی", "layout-dashboard", (
        ("نمای کلی کسب‌وکار", "overview", ""), ("مرکز اقدامات روزانه", "department", "#actions"),
        ("اهداف و شاخص‌های عملکرد", None, ""), ("مرکز اعلان‌های مدیریتی", None, ""), ("گزارش عملکرد دوره‌ای", "reports", ""),
    )),
    ("growth", "بازاریابی و رشد", "megaphone", (
        ("داشبورد بازاریابی", "growth_dashboard", ""), ("مدیریت جذب مشتری", "sales_list", ""), ("کانال‌های بازاریابی", "marketing_channels", ""), ("منابع ثبت‌شده جذب", "growth_dashboard", "#sources"),
        ("کمپین‌ها", "marketing_campaigns", ""), ("قیف تبدیل", "conversion_funnel", ""), ("بازده نقدی بازاریابی", "marketing_returns", ""), ("بخش‌بندی مخاطبان", "audience_segments", ""), ("کدهای تخفیف", "subscription_coupons", ""),
        ("معرفی مشتریان", "referrals", ""), ("همکاری‌های تجاری", None, ""), ("آزمایش‌های رشد", "growth_experiments", ""),
        ("تحقیقات بازار", None, ""), ("بودجه بازاریابی", "platform_budget", "#marketing-budget"), ("لینک‌ساز UTM", "utm_builder", ""), ("انتساب ثبت‌نام و خرید", "marketing_attribution", ""),
    )),
    ("sales", "فروش و سرنخ‌ها", "kanban", (
        ("داشبورد فروش", "sales_dashboard", ""), ("بانک سرنخ‌ها", "sales_list", ""), ("پایپ‌لاین فروش", "sales_board", ""),
        ("امتیازدهی سرنخ", "sales_list", "?sort=priority"), ("تماس‌ها و پیگیری‌ها", "sales_list", "?stage=due"), ("تقویم فروش", "sales_calendar", ""),
        ("دلایل عدم خرید", "sales_dashboard", "#loss-reasons"), ("پیش‌بینی فروش", None, ""), ("عملکرد تیم فروش", "sales_dashboard", "#sales-team"), ("فروش مجدد", None, ""),
    )),
    ("customers", "مدیریت و موفقیت مشتریان", "heart-handshake", (
        ("مدیریت سالن‌ها", "salons", ""), ("پرونده سالن", "salons", ""), ("راه‌اندازی ناتمام", "salons", "?status=setup"),
        ("موفقیت مشتریان", "customer_success", ""), ("امتیاز سلامت", "customer_success", "#health-directory"), ("نگهداشت و ریزش", "customer_success", "#retention"),
        ("بازیابی مشتری", "success_tasks", "?kind=recovery"), ("رضایت CSAT", "customer_feedback", "?kind=csat"), ("وفاداری NPS", "customer_feedback", "?kind=nps"),
        ("مصاحبه مشتریان", "customer_feedback", "?kind=interview"), ("درخواست امکانات", "customer_feedback", "?kind=feature"),
    )),
    ("finance", "درآمد و امور مالی", "wallet", (
        ("داشبورد مالی", "saas_finance", ""), ("اشتراک‌ها و پلن‌ها", "subscriptions", ""),
        ("سفارش‌ها و پرداخت‌ها", "subscriptions", ""), ("تمدید اشتراک‌ها", "subscriptions", "#subscription-health-heading"),
        ("پرداخت ناموفق", None, ""), ("بازپرداخت‌ها", "platform_refunds", ""), ("هزینه پلتفرم", "platform_expenses", ""), ("هزینه‌های دوره‌ای", "expense_schedules", ""), ("جریان نقدی ثبت‌شده", "saas_finance", "#cash-flow"),
        ("اقتصاد مشتری CAC / LTV", "saas_finance", "#unit-economics"), ("MRR / ARR", "saas_finance", "#recurring"), ("قیمت‌گذاری", None, ""), ("بودجه و پیش‌بینی مالی", "platform_budget", ""),
    )),
    ("content", "سئو و بازاریابی محتوا", "search", (
        ("داشبورد سئو", "seo_dashboard", ""), ("مدیریت مقالات", "articles", ""), ("تقویم محتوا", "seo_plans", ""), ("کلمات کلیدی", "seo_keywords", ""),
        ("صفحات فرود", "seo_landings", ""), ("تحلیل رقبا", "seo_competitors", ""), ("سرچ کنسول (ثبت گزارش)", "seo_dashboard", "#external-metrics"), ("گوگل آنالیتیکس (ثبت گزارش)", "seo_dashboard", "#external-metrics"),
        ("سلامت فنی سئو", "seo_technical", ""), ("فرصت محتوایی", "seo_keywords", "?status=idea"), ("رسانه‌ها و تصاویر", "seo_audit", "?issue=cover"), ("تبدیل محتوا", "seo_conversions", ""),
    )),
    ("social", "شبکه‌های اجتماعی", "instagram", (
        ("داشبورد اجتماعی", "social_dashboard", ""), ("اینستاگرام", "social_dashboard", "?network=instagram#accounts"), ("تلگرام", "social_dashboard", "?network=telegram#accounts"), ("تقویم انتشار", "social_dashboard", "#calendar"),
        ("بانک ایده", "social_dashboard", "#ideas"), ("تعامل مخاطبان", "social_dashboard", "#engagement"), ("تبدیل به مشتری", "social_dashboard", "#conversion"), ("اینفلوئنسرها", "social_dashboard", "#partners"),
    )),
    ("intelligence", "هوشمندی کسب‌وکار و محصول", "brain", (
        ("تحلیل رفتار", "bi_dashboard", ""), ("استفاده از امکانات", "bi_dashboard", "#features"),
        ("تحلیل گروهی Cohort", "bi_cohorts", ""), ("گزارش‌های مدیریتی", "reports", ""), ("عملکرد محصول", "bi_dashboard", ""),
        ("شاخص ستاره شمالی", "bi_dashboard", "#north-star"), ("مسیر کاربران", "bi_journey", ""), ("نقشه راه محصول", "bi_roadmap", ""),
        ("اولویت‌بندی امکانات", "bi_roadmap", ""), ("کیفیت داده", "bi_quality", ""), ("خروجی گزارش‌ها", "bi_dashboard", "#exports"),
    )),
    ("automation", "اتوماسیون و ارتباطات", "workflow", (
        ("گردش‌کارهای خودکار", "platform_workflows", ""), ("اتوماسیون بازاریابی", "platform_communications", ""), ("اتوماسیون فروش", "sales_automation", ""),
        ("اتوماسیون نگهداشت", "automation_lifecycle", ""), ("مدیریت پیامک", "platform_communications", "?channel=sms"), ("بازاریابی ایمیلی", "platform_communications", "?channel=email"),
        ("قالب پیام", "platform_communications", "#templates"), ("زمان‌بندی ارسال", "platform_communications", "#queue"), ("گزارش صف پیام", "platform_communications", "#report"), ("رضایت و لغو دریافت", "communication_preferences", ""),
    )),
    ("support", "پشتیبانی و تجربه مشتری", "headset", (
        ("صندوق پشتیبانی", "support_center", ""), ("پیام‌های سایت", "inquiries", ""), ("عملکرد پشتیبانی", "support_center", "#team"),
        ("زمان پاسخ SLA", "support_center", "#sla"), ("مرکز بازخورد", "customer_feedback", ""), ("شکایات", "customer_feedback", "?kind=complaint"), ("پایگاه دانش", "support_knowledge", ""), ("سؤالات متداول", "support_knowledge", "?kind=faq"),
    )),
    ("system", "عملیات و مدیریت سیستم", "settings-2", (
        ("مدیریت کاربران", "users", ""), ("تیم داخلی", "operations_team", ""), ("بازبینی دسترسی‌ها", "operations_access", ""),
        ("امنیت و لاگ‌ها", "audit", ""), ("وضعیت پیکربندی سیستم", "operations_health", ""), ("ثبت رخدادها", "operations_registry", "?kind=incident"),
        ("نسخه‌ها و انتشار", "operations_registry", "?kind=release"), ("سوابق پشتیبان‌گیری و بازیابی", "operations_registry", "?kind=backup"), ("یکپارچه‌سازی‌ها", "operations_health", "#integrations"),
        ("حریم خصوصی داده‌ها", "operations_registry", "?kind=privacy"), ("درخواست تغییر تنظیمات", "operations_registry", "?kind=config"),
    )),
)


def departments():
    output = []
    for slug, title, icon, items in DEPARTMENTS:
        links = []
        for label, route, suffix in items:
            url = None
            if route == "department":
                url = reverse("platform_admin:department", kwargs={"slug": slug}) + suffix
            elif route:
                url = reverse("platform_admin:" + route) + suffix
            links.append({"label": label, "url": url})
        output.append({"slug": slug, "title": title, "icon": icon, "items": links,
                       "url": reverse("platform_admin:department", kwargs={"slug": slug})})
    return output
