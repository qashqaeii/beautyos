from django import template
from apps.platform_admin.department_catalog import DEPARTMENTS
register = template.Library()

@register.simple_tag
def department_navigation():
    return [(slug,title,icon) for slug,title,icon,_ in DEPARTMENTS]


@register.simple_tag(takes_context=True)
def sidebar_navigation(context):
    from django.urls import reverse
    match = context["request"].resolver_match
    route = match.url_name if match else ""
    kwargs = match.kwargs if match else {}
    primary = [
        ("نمای کلی", "layout-dashboard", "overview", ("overview",)),
        ("سالن‌ها", "store", "salons", ("salons", "salon_detail", "salon_status")),
        ("کاربران", "users-round", "users", ("users", "user_detail", "user_status")),
    ]
    children = {
        "finance": [("اشتراک‌ها و پلن‌ها", "credit-card", "subscriptions", ("subscription_correct",))],
        "content": [("مقالات", "newspaper", "articles", ("article_new", "article_edit", "article_preview", "article_action"))],
        "intelligence": [("گزارش‌ها", "chart-no-axes-combined", "reports", ())],
        "support": [("صندوق پشتیبانی", "inbox", "support", ("ticket_detail", "ticket_reply")),
                    ("پیام‌های سایت", "mail-open", "inquiries", ("inquiry_detail",))],
        "system": [("سلامت عملیاتی", "heart-pulse", "operations_health", ()),
                   ("لاگ و امنیت", "shield-check", "audit", ()),
                   ("آمادگی انتشار", "rocket", "system", ())],
    }
    def link(item):
        label, icon, name, aliases = item
        return {"label": label, "icon": icon, "url": reverse("platform_admin:" + name),
                "active": route == name or route in aliases}
    groups = []
    main = [link(item) for item in primary]
    owner = None
    if route == "department":
        owner = kwargs.get("slug")
    elif not any(item["active"] for item in main):
        for slug, items in children.items():
            if any(link(item)["active"] for item in items):
                owner = slug
                break
        if owner is None:
            prefixes = (("seo_", "content"), ("social_", "social"), ("bi_", "intelligence"),
                        ("operations_", "system"), ("marketing_", "growth"), ("growth_", "growth"),
                        ("sales_", "sales"), ("platform_workflow", "automation"),
                        ("platform_communication", "automation"), ("platform_message", "automation"),
                        ("communication_", "automation"), ("automation_", "automation"),
                        ("support_", "support"), ("customer_", "customers"), ("success_", "customers"),
                        ("platform_expense", "finance"), ("expense_schedule", "finance"),
                        ("platform_refund", "finance"), ("platform_budget", "finance"),
                        ("saas_finance", "finance"))
            owner = next((slug for prefix, slug in prefixes if route.startswith(prefix)), None)
            if route == "sales_automation":
                owner = "automation"
            if owner is None:
                owner = next((slug for slug, _, _, items in DEPARTMENTS
                              if any(name == route for _, name, _ in items)), None)
    for slug, title, icon, _ in DEPARTMENTS:
        links = [link(item) for item in children.get(slug, [])]
        groups.append({"slug": slug, "label": title, "icon": icon,
                       "url": reverse("platform_admin:department", kwargs={"slug": slug}),
                       "active": owner == slug, "current": route == "department" and owner == slug,
                       "children": links})
    return {"primary": main, "groups": groups}
