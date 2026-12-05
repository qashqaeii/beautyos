"""Operator-only department workspace with grounded operational summaries."""
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from django import forms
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
    if slug in ("customers", "intelligence"):
        metrics = [
            ("کل سالن‌ها", Salon.objects.count()),
            ("سالن دارای رویداد در ۷ روز", recent.values("salon_id").distinct().count()),
            ("سالن با تکمیل نوبت در ۷ روز", recent.filter(kind=PlatformActivityEvent.Kind.APPOINTMENT_COMPLETED).values("salon_id").distinct().count()),
            ("راه‌اندازی ناتمام", Salon.objects.filter(settings__onboarding_completed_at__isnull=True).count()),
        ]
        actions = followup_queue(now=now)
    elif slug == "finance":
        health = subscription_health(now=now)
        paid = PlatformSubscriptionOrder.objects.filter(status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now)
        metrics = [
            ("اشتراک معتبر زمانی", health["valid_active"]),
            ("انقضا تا ۷ روز", health["expiring_soon"]),
            ("سفارش تأییدشده", paid.count()),
            ("فروش تأییدشده ۳۰ روز اخیر (تومان)", paid.filter(verified_at__gte=now-timedelta(days=30)).aggregate(total=Sum("amount_toman"))["total"] or 0),
        ]
    elif slug == "support":
        metrics = [
            ("درخواست باز", SupportTicket.objects.filter(status=SupportTicket.Status.OPEN).count()),
            ("در حال پیگیری", SupportTicket.objects.filter(status=SupportTicket.Status.IN_PROGRESS).count()),
            ("پیام جدید سایت", ContactInquiry.objects.filter(status=ContactInquiry.Status.NEW).count()),
        ]
    elif slug == "content":
        metrics = [("مقاله منتشرشده", BlogPost.published_qs().count())]
    elif slug == "system":
        metrics = [("کاربران ثبت‌شده", User.objects.count()), ("مدیر فعال پلتفرم", User.objects.filter(is_active=True,is_superuser=True).count())]
    return render(request, "platform_admin/department.html", {"department":current,"metrics":metrics,"actions":actions})


class UTMForm(forms.Form):
    url = forms.URLField(label="آدرس صفحه مقصد", max_length=1500)
    source = forms.CharField(label="منبع", max_length=100)
    medium = forms.CharField(label="رسانه", max_length=100)
    campaign = forms.CharField(label="کمپین", max_length=100)
    content = forms.CharField(label="محتوا", max_length=100, required=False)
    term = forms.CharField(label="عبارت", max_length=100, required=False)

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
def utm_builder(request):
    form = UTMForm(request.POST if request.method == "POST" else None)
    result = form.build() if request.method == "POST" and form.is_valid() else ""
    return render(request,"platform_admin/utm_builder.html",{"form":form,"result":result})
