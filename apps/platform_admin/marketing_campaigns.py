"""Internal campaign planning; no automatic ad launch or inferred attribution."""
from datetime import date, timedelta
from urllib.parse import urlencode
from django import forms
from apps.core.widgets import JalaliDateWidget, GroupedTomanInput
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods
from apps.core.utils.dates import parse_jalali_date, to_jalali
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import MarketingCampaign, MarketingChannel


class JalaliDateField(forms.Field):
    def to_python(self, value):
        value = str(value or '').strip()
        if not value:
            return None
        if len(value) > 10:
            raise forms.ValidationError('تاریخ نامعتبر است.')
        try:
            return date.fromisoformat(value) if '-' in value else parse_jalali_date(value)
        except (ValueError, OverflowError) as exc:
            raise forms.ValidationError("تاریخ شمسی معتبر وارد کنید.") from exc


class CampaignForm(forms.ModelForm):
    starts_on = JalaliDateField(label="شروع شمسی", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))
    ends_on = JalaliDateField(label="پایان شمسی", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))

    class Meta:
        model = MarketingCampaign
        fields = ("name", "code", "channel", "channel_ref", "objective", "starts_on", "ends_on", "budget_toman", "target_leads", "status")
        labels = {"name": "عنوان کمپین", "code": "شناسه یکتای لاتین (UTM)", "channel": "کانال انتشار",
                  "objective": "هدف کمپین", "budget_toman": "بودجه برنامه‌ریزی‌شده (تومان)",
                  "target_leads": "هدف تعداد سرنخ", "status": "وضعیت"}
        widgets = {"objective": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["channel"].required = False
        self.fields["channel"].label = "برچسب قدیمی کانال (اختیاری)"
        self.fields["channel_ref"].label = "کانال ثبت‌شده"
        self.fields["channel_ref"].queryset = MarketingChannel.objects.filter(Q(is_active=True) | Q(pk=self.instance.channel_ref_id))
        self.fields["budget_toman"].widget = GroupedTomanInput()
        self.fields["channel_ref"].empty_label = "انتخاب کانال"
        self.fields["code"].widget.attrs["dir"] = "ltr"
        if self.instance.pk:
            self.fields["code"].widget.attrs["readonly"] = True
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"
            field.error_messages.update({"required":"تکمیل این فیلد الزامی است.","invalid":"مقدار معتبر نیست."})

    def clean_code(self):
        code = self.cleaned_data["code"]
        if self.instance.pk and self.instance.code != code:
            raise forms.ValidationError("شناسه کمپین پس از ایجاد ثابت است.")
        return code

    def clean(self):
        data = super().clean()
        start, end = data.get("starts_on"), data.get("ends_on")
        if start and end and end < start:
            self.add_error("ends_on", "پایان نباید قبل از شروع باشد.")
        if not data.get("channel_ref") and not data.get("channel"):
            self.add_error("channel_ref", "کانال ثبت‌شده یا برچسب منبع الزامی است.")
        return data


def _directory_filters(request):
    return {key: request.GET[key] for key in ("q", "status", "channel", "scope", "layout", "page") if request.GET.get(key)}


def _listing(request, form=None, campaign=None):
    qs = MarketingCampaign.objects.select_related("channel_ref")
    today = timezone.localdate()
    running = Q(status="active", starts_on__lte=today, ends_on__gte=today)
    overdue = Q(status="active", ends_on__lt=today)
    ending = running & Q(ends_on__lte=today + timedelta(days=7))
    missing = Q(objective__regex=r"^\\s*$")
    unmapped = Q(channel_ref__isnull=True)
    review = overdue | missing | unmapped | Q(status="active", channel_ref__is_active=False)
    scopes = {"running": (running, "فعال در بازه زمانی"), "ending": (ending, "نزدیک پایان (۷ روز)"),
              "overdue": (overdue, "تاریخ پایان گذشته و هنوز فعال"), "review": (review, "نیازمند بررسی"),
              "missing": (missing, "بدون هدف مشخص"), "scheduled": (Q(status="active", starts_on__gt=today), "شروع در آینده")}
    summary = qs.aggregate(total=Count("pk"), running=Count("pk", filter=running),
        drafts=Count("pk", filter=Q(status="draft")), ending=Count("pk", filter=ending),
        overdue=Count("pk", filter=overdue), review=Count("pk", filter=review),
        unmapped=Count("pk", filter=unmapped), missing=Count("pk", filter=missing),
        budget=Sum("budget_toman", filter=running))
    choices = MarketingCampaign._meta.get_field("status").choices
    status = request.GET.get("status", "")
    if status in dict(choices):
        qs = qs.filter(status=status)
    else:
        status = ""
    channels = list(MarketingChannel.objects.all())
    channel = request.GET.get("channel", "")
    channel_options = [("unmapped", "بدون کانال ساختاریافته"), ("inactive", "کمپین فعال با کانال غیرفعال")] + [(str(c.pk), c.name) for c in channels]
    if channel == "unmapped":
        qs = qs.filter(unmapped)
    elif channel == "inactive":
        qs = qs.filter(channel_ref__is_active=False, status="active")
    elif channel in dict(channel_options):
        qs = qs.filter(channel_ref_id=int(channel))
    else:
        channel = ""
    scope = request.GET.get("scope", "")
    if scope in scopes:
        qs = qs.filter(scopes[scope][0])
    else:
        scope = ""
    q = request.GET.get("q", "").strip()[:120]
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(channel__icontains=q) | Q(channel_ref__name__icontains=q) | Q(objective__icontains=q))
    layout = "grid" if request.GET.get("layout") == "grid" else "table"
    filters = {k: val for k, val in dict(q=q,status=status,channel=channel,scope=scope).items() if val}
    query = urlencode({**filters, "layout": layout})
    page = Paginator(qs.order_by("-starts_on", "-pk"), 24).get_page(request.GET.get("page"))
    for item in page:
        duration = (item.ends_on - item.starts_on).days + 1
        item.elapsed = max(0, min(100, round(100 * (today-item.starts_on).days / duration))) if duration > 0 else 0
        if today > item.ends_on:
            item.elapsed = 100
        item.needs_review = (item.status == "active" and item.ends_on < today)
    directory_query = query + ("&page=" + str(page.number) if page.number > 1 else "")
    kpis = [
        ("Total Campaigns", "کل کمپین‌ها", "megaphone", summary["total"], "", ""),
        ("Active Campaigns", "فعال در بازه زمانی", "play-circle", summary["running"], "scope=running", ""),
        ("Draft Campaigns", "پیش‌نویس‌ها", "file-text", summary["drafts"], "status=draft", ""),
        ("Ending Soon", "نزدیک پایان", "calendar-clock", summary["ending"], "scope=ending", ""),
        ("Needs Review", "نیازمند بررسی", "alert-circle", summary["review"], "scope=review", ""),
        ("Planned Budget", "بودجه کمپین‌های جاری", "wallet", summary["budget"] or 0, "scope=running", "تومان"),
    ]
    return render(request, "platform_admin/marketing_campaigns.html", {
        "summary": summary, "page": page, "kpis": kpis,
        "status": status, "choices": choices, "q": q, "today": today,
        "channel_filter": channel, "channel_options": channel_options, "channel_label": dict(channel_options).get(channel, ""),
        "scope": scope, "scope_options": [(k, val[1]) for k,val in scopes.items()], "scope_label": scopes[scope][1] if scope else "",
        "layout": layout, "query": query, "directory_query": directory_query, "filter_query": urlencode(filters),
        "has_filters": bool(filters), "form": form, "campaign": campaign, "show_form": form is not None,
    })


@platform_required
@require_GET
def index(request):
    return _listing(request)


@platform_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit(request, pk=None):
    query = MarketingCampaign.objects.select_for_update() if request.method == "POST" else MarketingCampaign.objects
    campaign = get_object_or_404(query, pk=pk) if pk is not None else None
    form = CampaignForm(request.POST if request.method == "POST" else None, instance=campaign)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        if obj.channel_ref_id:
            obj.channel = obj.channel_ref.code
        obj.updated_by = request.user
        obj.save()
        filters = _directory_filters(request)
        return redirect(reverse("platform_admin:marketing_campaigns") + ("?" + urlencode(filters) if filters else ""))
    return _listing(request, form=form, campaign=campaign)
