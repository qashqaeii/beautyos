"""Operator-only department workspace with grounded operational summaries."""
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from django import forms
import hashlib
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import redirect
from django.views.decorators.http import require_http_methods
from apps.platform_admin.models import MarketingChannel, MarketingCampaign, TrackingLink
from apps.platform_admin.attribution import CODE, MEDIUM
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.db.models import Sum
from apps.platform_admin.guards import platform_required
from apps.platform_admin.department_catalog import departments
from apps.platform_admin.models import PlatformActivityEvent, PlatformSubscriptionOrder, SupportTicket
from apps.platform_admin.followups import followup_queue
from apps.platform_admin.subscription_health import subscription_health
from apps.salons.models import Salon
from apps.website.models import ContactInquiry, BlogPost
from apps.accounts.models import User


@platform_required
def department(request, slug):
    current = next((d for d in departments() if d["slug"] == slug), None)
    if current is None:
        raise Http404
    if slug == "sales":
        from apps.platform_admin.sales_views import sales_dashboard
        return sales_dashboard(request)
    if slug == "automation":
        from apps.platform_admin.automation_workspace import workspace_context
        raw = request.GET.get("days", "30")
        days = int(raw) if raw in ("7", "30", "90") else 30
        return render(request, "platform_admin/automation_workspace.html", {
            "department": current, **workspace_context(days=days),
        })
    if slug == "social":
        from apps.platform_admin.social_workspace import dashboard
        return dashboard(request)
    if slug == "growth":
        groups = [["Marketing Intelligence","تحلیل عملکرد جذب","chart-no-axes-combined",[["داشبورد بازاریابی","growth_dashboard","","chart-no-axes-combined","شاخص‌های جذب و هزینه مشتری"],["قیف تبدیل","conversion_funnel","","filter","تحلیل مراحل تبدیل"],["منابع ثبت‌شده جذب","growth_dashboard","#sources","chart-bar","برچسب‌های واقعی ثبت‌شده در CRM"]]],["Acquisition Management","مدیریت جذب و کمپین","target",[["بانک سرنخ‌ها","sales_list","","users","دسترسی به CRM فروش موجود"],["کمپین‌ها","marketing_campaigns","","megaphone","برنامه‌ریزی و مدیریت کمپین"],["بخش‌بندی مخاطبان","audience_segments","","list-filter","گروه‌بندی مخاطبان"]]],["Attribution & Tracking","ردیابی و انتساب","git-branch",[["کانال‌های بازاریابی","marketing_channels","","radio","تعریف کانال‌های رسمی"],["لینک‌ساز UTM","utm_builder","","link","ساخت لینک ردیابی"],["انتساب ثبت‌نام و خرید","marketing_attribution","","scan-search","انتساب ثبت‌نام و خرید تأییدشده"]]],["Growth Engineering","مهندسی رشد","flask-conical",[["آزمایش‌های رشد","growth_experiments","","flask-conical","مدیریت فرضیه‌ها و آزمایش‌ها"],["معرفی مشتریان","referrals","","share-2","بازاریابی ارجاعی"],["کدهای تخفیف","subscription_coupons","","ticket-percent","مدیریت تخفیف اشتراک"]]],["Marketing Economics","اقتصاد بازاریابی","wallet",[["بودجه بازاریابی","platform_budget","#marketing-budget","wallet","بودجه در مرکز مالی موجود"],["بازده نقدی بازاریابی","marketing_returns","","trending-up","بازده نقدی مستند کمپین‌ها"]]]]
        sections = [
            {"title": title, "label": label, "icon": icon,
             "items": [{"label": name, "url": reverse("platform_admin:" + route) + suffix,
                        "icon": item_icon, "description": description}
                       for name, route, suffix, item_icon, description in items]}
            for title, label, icon, items in groups
        ]
        return render(request, "platform_admin/growth_workspace.html", {
            "department": current, "sections": sections,
        })
    now = timezone.now()
    recent = PlatformActivityEvent.objects.filter(occurred_at__gte=now-timedelta(days=7), occurred_at__lt=now)
    metrics = []
    actions = None
    if slug == "command":
        from apps.platform_admin.executive_command import executive_snapshot
        raw = request.GET.get("days", "30")
        days = int(raw) if raw in ("7", "30", "90") else 30
        return render(request, "platform_admin/executive_command.html", {
            "department": current, **executive_snapshot(days=days, now=now),
        })
    if slug == "customers":
        from apps.platform_admin.customer_workspace import workspace_context
        return render(request, "platform_admin/customer_workspace.html", {
            "department": current, **workspace_context(now=now),
        })
    if slug == "intelligence":
        from apps.platform_admin.business_intelligence import dashboard
        return dashboard(request)
    elif slug == "finance":
        from apps.platform_admin.finance_workspace import workspace_context
        raw = request.GET.get("days", "30")
        days = int(raw) if raw in ("7", "30", "90") else 30
        return render(request, "platform_admin/finance_workspace.html", {
            "department": current, **workspace_context(days=days, now=now),
        })
    elif slug == "support":
        from apps.platform_admin.support_center import dashboard
        return dashboard(request)
    elif slug == "content":
        from apps.platform_admin.content_workspace import workspace_context
        return render(request, "platform_admin/content_workspace.html", {
            "department": current, **workspace_context(request.GET, now=now),
        })
    elif slug == "system":
        from apps.platform_admin.operations_center import overview_context
        raw = request.GET.get("days", "30")
        days = int(raw) if raw in ("7", "30", "90") else 30
        return render(request, "platform_admin/operations_overview.html", {
            "department": current, **overview_context(days=days),
        })
    return render(request, "platform_admin/department.html", {"department":current,"metrics":metrics,"actions":actions})


class UTMForm(forms.Form):
    url = forms.URLField(label="آدرس صفحه مقصد", max_length=1500)
    source = forms.CharField(label="Campaign Source", max_length=80)
    medium = forms.CharField(label="رسانه", max_length=100)
    campaign = forms.CharField(label="Campaign Name", max_length=80)
    content = forms.CharField(label="محتوا", max_length=100, required=False)
    term = forms.CharField(label="عبارت", max_length=100, required=False)

    title = forms.CharField(label="عنوان لینک", max_length=150, required=False)
    def clean(self):
        data = super().clean()
        for key, pattern in (("source", CODE), ("campaign", CODE), ("medium", MEDIUM)):
            if data.get(key) and not pattern.fullmatch(data[key]):
                self.add_error(key, "فقط حروف لاتین، عدد، خط تیره و زیرخط مجاز است.")
        campaign = MarketingCampaign.objects.select_related("channel_ref").filter(code=data.get("campaign")).first()
        if campaign and (not campaign.channel_ref or not campaign.channel_ref.is_active or campaign.channel_ref.code != data.get("source")):
            self.add_error("source", "منبع باید با کانال فعال ثبت‌شده کمپین یکسان باشد.")
        return data

    def clean_url(self):
        value = self.cleaned_data["url"]
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or parts.username or parts.password:
            raise forms.ValidationError("آدرس HTTP یا HTTPS بدون اطلاعات ورود وارد کنید.")
        return value

    def build(self):
        parts = urlsplit(self.cleaned_data["url"])
        names = {"utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"}
        pairs = [(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True) if k.lower() not in names]
        pairs += [("utm_"+k,self.cleaned_data[k]) for k in ("source","medium","campaign","content","term") if self.cleaned_data[k]]
        return urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode(pairs),parts.fragment))


@platform_required
@require_http_methods(["GET", "POST"])
def utm_builder(request):
    form = UTMForm(request.POST if request.method == "POST" else None)
    result = ""
    if request.method == "POST" and form.is_valid():
        result = form.build()
        if request.POST.get("action") == "save":
            data = form.cleaned_data
            link, created = TrackingLink.objects.get_or_create(
                fingerprint=hashlib.sha256(result.encode()).hexdigest(),
                defaults={"title": data["title"] or data["campaign"], "url": result,
                    "source": data["source"], "medium": data["medium"], "campaign_code": data["campaign"],
                    "created_by": request.user})
            return redirect(reverse("platform_admin:utm_builder") + "?saved=" + str(link.pk) + ("&duplicate=1" if not created else ""))
    q = request.GET.get("q", "").strip()[:100]
    links = TrackingLink.objects.all()
    if q:
        links = links.filter(Q(title__icontains=q)|Q(source__icontains=q)|Q(campaign_code__icontains=q)|Q(medium__icontains=q))
    saved = request.GET.get("saved", "")
    selected = TrackingLink.objects.filter(pk=int(saved)).first() if saved.isascii() and saved.isdigit() and len(saved)<18 else None
    if selected:
        result = selected.url
    campaigns = list(MarketingCampaign.objects.filter(channel_ref__is_active=True).values("name","code","channel_ref__code","status"))
    channels = list(MarketingChannel.objects.filter(is_active=True).values("name","code"))
    return render(request,"platform_admin/utm_builder.html",{"form":form,"result":result,"campaigns":campaigns,"channels":channels,
        "page":Paginator(links,20).get_page(request.GET.get("page")),"q":q,"saved":selected,"duplicate":request.GET.get("duplicate")=="1"})
