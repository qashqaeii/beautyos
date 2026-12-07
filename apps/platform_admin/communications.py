"""Internal communication preparation. No live provider or outbound network calls."""
from datetime import datetime
from urllib.parse import urlencode
from django import forms
from django.urls import reverse
from django.http import HttpResponseBadRequest
from apps.core.widgets import JalaliDateWidget
from apps.platform_admin.marketing_campaigns import JalaliDateField
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformContactPreference, PlatformMessageTemplate, PlatformMessage, PlatformWorkflow, PlatformWorkflowExecution, CustomerSuccessTask
from apps.platform_admin.platform_workflows import candidates


class PreferenceForm(forms.Form):
    user = forms.ModelChoiceField(queryset=get_user_model().objects.filter(is_active=True), label="مخاطب")
    channel = forms.ChoiceField(choices=[("sms","پیامک"),("email","ایمیل")], label="کانال")
    destination = forms.CharField(required=False, max_length=254, label="آدرس ایمیل")
    opted_in = forms.TypedChoiceField(choices=[("0","عدم رضایت یا لغو دریافت"),("1","رضایت صریح دریافت پیام")], coerce=lambda value: value == "1", initial="0", widget=forms.RadioSelect, label="وضعیت رضایت")
    evidence = forms.CharField(max_length=500, label="مستند رضایت یا لغو دریافت", widget=forms.Textarea(attrs={"rows":3}))
    def __init__(self, *args, record=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.record = record
        self.fields["user"].empty_label = "انتخاب مخاطب"
        self.fields["user"].label_from_instance = lambda user: f"{user.full_name or 'بدون نام'} · {user.display_phone}"
        for name, field in self.fields.items():
            if name != "opted_in":
                field.widget.attrs["class"] = "input-field"
        if record:
            self.fields["user"].queryset = get_user_model().objects.filter(pk=record.user_id)
            for name in ("user", "channel"):
                self.fields[name].disabled = True
    def clean(self):
        data = super().clean()
        user = data.get("user")
        if user and not user.is_active and data.get("opted_in"):
            self.add_error("opted_in", "ثبت رضایت فعال برای کاربر غیرفعال مجاز نیست.")
        if data.get("channel") == "sms" and user:
            data["destination"] = user.phone
        elif data.get("channel") == "email":
            try:
                validate_email(data.get("destination", ""))
            except ValidationError:
                self.add_error("destination", "ایمیل معتبر وارد کنید.")
        return data


@transaction.atomic
def set_preference(*, user, channel, destination, opted_in, evidence, actor):
    get_user_model().objects.select_for_update().get(pk=user.pk)
    obj,_=PlatformContactPreference.objects.select_for_update().get_or_create(user=user,channel=channel,
        defaults={"destination":destination,"evidence":evidence})
    changed=obj.destination!=destination
    obj.destination=destination
    obj.opted_in=opted_in
    obj.evidence=evidence
    obj.recorded_by=actor
    obj.save()
    if changed or not opted_in:
        PlatformMessage.objects.filter(preference=obj,status="queued").update(status="blocked",reason="لغو رضایت یا تغییر مقصد",updated_at=timezone.now())
    return obj


class TemplateForm(forms.ModelForm):
    class Meta:
        model=PlatformMessageTemplate
        fields=("title","channel","subject","body")
        labels={"title":"عنوان","channel":"کانال","subject":"موضوع ایمیل","body":"متن پیام"}
    def __init__(self, *args, channel="", **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"
        self.fields["body"].widget.attrs.update({"rows": 4, "maxlength": 2000})
        if channel:
            self.fields["channel"].initial = channel
            self.fields["channel"].disabled = True
    def clean(self):
        data=super().clean()
        if data.get("channel") == "sms":
            data["subject"] = ""
        if data.get("channel")=="email" and not data.get("subject","").strip():
            self.add_error("subject","موضوع ایمیل الزامی است.")
        return data


class QueueForm(forms.Form):
    preference = forms.ModelChoiceField(queryset=PlatformContactPreference.objects.filter(opted_in=True,user__is_active=True), label="مخاطب دارای رضایت")
    template = forms.ModelChoiceField(queryset=PlatformMessageTemplate.objects.all(), label="قالب پیام")
    scheduled_at = forms.DateTimeField(required=False, widget=forms.HiddenInput())
    scheduled_date = JalaliDateField(required=False, label="تاریخ شمسی", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))
    scheduled_time = forms.TimeField(required=False, label="ساعت", widget=forms.TimeInput(attrs={"type":"time"}))

    def __init__(self, *args, channel="", **kwargs):
        super().__init__(*args, **kwargs)
        if channel:
            self.fields["preference"].queryset = self.fields["preference"].queryset.filter(channel=channel)
            self.fields["template"].queryset = self.fields["template"].queryset.filter(channel=channel)
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"
        self.fields["preference"].empty_label = "انتخاب مخاطب"
        self.fields["template"].empty_label = "انتخاب قالب"

    def clean(self):
        data = super().clean()
        day, clock = data.get("scheduled_date"), data.get("scheduled_time")
        if day and clock:
            data["scheduled_at"] = timezone.make_aware(datetime.combine(day, clock))
        elif not data.get("scheduled_at") or day or clock:
            if not day:
                self.add_error("scheduled_date", "تاریخ را انتخاب کنید.")
            if not clock:
                self.add_error("scheduled_time", "ساعت را انتخاب کنید.")
        value = data.get("scheduled_at")
        if value and value <= timezone.now():
            self.add_error("scheduled_date", "زمان باید در آینده باشد.")
        pref, template = data.get("preference"), data.get("template")
        if pref and template and pref.channel != template.channel:
            self.add_error("template", "کانال قالب و مخاطب باید یکسان باشد.")
        return data


@transaction.atomic
def queue_message(*, preference, template, scheduled_at, actor):
    pref=PlatformContactPreference.objects.select_for_update().select_related("user").get(pk=preference.pk)
    if not pref.opted_in or not pref.user.is_active or pref.channel!=template.channel or scheduled_at<=timezone.now():
        raise ValidationError("رضایت، کانال یا زمان نامعتبر است.")
    if pref.channel=="sms" and pref.destination!=pref.user.phone:
        raise ValidationError("شماره حساب تغییر کرده است.")
    return PlatformMessage.objects.get_or_create(preference=pref,template=template,scheduled_at=scheduled_at,
        defaults={"destination":pref.destination,"subject":template.subject,"body":template.body,"created_by":actor})


@platform_required
@require_http_methods(["GET","POST"])
def preferences(request):
    channel = request.GET.get("channel", "")
    channel = channel if channel in ("sms", "email") else ""
    state = request.GET.get("state", "")
    state = state if state in ("allowed", "denied") else ""
    q = request.GET.get("q", "").strip()[:120]
    base_url = reverse("platform_admin:communication_preferences")
    query = urlencode({"channel": channel, "state": state, "q": q})
    return_url = base_url + "?" + query
    modal = request.GET.get("modal", "")
    raw = request.GET.get("item", "")
    record = None
    if modal in ("edit", "detail"):
        if not (raw.isascii() and raw.isdigit() and len(raw) < 19):
            return HttpResponseBadRequest("شناسه نامعتبر است.")
        record = get_object_or_404(PlatformContactPreference.objects.select_related("user", "recorded_by"), pk=int(raw))
    elif modal != "new":
        modal = ""
    if request.method == "POST" and modal == "detail":
        return HttpResponseBadRequest("عملیات نامعتبر است.")
    initial = {"channel": channel or "sms"}
    if record:
        initial = {"user": record.user_id, "channel": record.channel,
                   "destination": record.destination, "opted_in": "1" if record.opted_in else "0"}
    form = PreferenceForm(request.POST if request.method == "POST" else None,
                          initial=initial, record=record)
    if request.method == "POST":
        modal = "edit" if record else "new"
        if form.is_valid():
            set_preference(actor=request.user, **form.cleaned_data)
            return redirect(return_url)
    qs = PlatformContactPreference.objects.select_related("user", "recorded_by").order_by("-updated_at", "-pk")
    summary_qs = qs.filter(channel=channel) if channel else qs
    summary = summary_qs.aggregate(
        total=Count("pk"), allowed=Count("pk", filter=Q(opted_in=True)),
        denied=Count("pk", filter=Q(opted_in=False)),
        users=Count("user_id", distinct=True),
    )
    qs = summary_qs
    if state:
        qs = qs.filter(opted_in=state == "allowed")
    if q:
        digits = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        qs = qs.filter(Q(user__full_name__icontains=q) | Q(user__phone__icontains=digits) | Q(destination__icontains=digits))
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "platform_admin/communication_preferences.html", {
        "form": form, "page": page, "record": record, "modal": modal,
        "summary": summary, "channel": channel, "state": state, "q": q,
        "return_url": return_url,
        "channels": [(key, label, base_url + "?" + urlencode({"channel": key, "state": state, "q": q}))
                     for key, label in (("", "همه کانال‌ها"), ("sms", "پیامک"), ("email", "ایمیل"))],
    })


def communication_filters(request):
    channel = request.GET.get("channel", "")
    channel = channel if channel in ("sms", "email") else ""
    tab = "templates" if request.GET.get("tab") == "templates" else "queue"
    status = request.GET.get("status", "")
    status = status if status in ("queued", "due", "blocked", "canceled") else ""
    q = request.GET.get("q", "").strip()[:120]
    return channel, tab, status, q


def communication_url(channel, tab, status, q):
    return reverse("platform_admin:platform_communications") + "?" + urlencode(
        {"channel": channel, "tab": tab, "status": status, "q": q})


@platform_required
@require_http_methods(["GET","POST"])
def desk(request):
    channel, tab, status, q = communication_filters(request)
    return_url = communication_url(channel, tab, status, q)
    action = request.POST.get("action")
    modal = action if request.method == "POST" else request.GET.get("modal", "")
    template_form = TemplateForm(request.POST if action == "template" else None, channel=channel)
    queue_form = QueueForm(request.POST if action == "queue" else None, channel=channel)
    if request.method == "POST":
        if action == "template" and template_form.is_valid():
            template_form.save()
            return redirect(communication_url(channel, "templates", status, q))
        if action == "queue" and queue_form.is_valid():
            data = queue_form.cleaned_data
            try:
                queue_message(actor=request.user, preference=data["preference"], template=data["template"], scheduled_at=data["scheduled_at"])
            except ValidationError as exc:
                queue_form.add_error(None, exc)
            else:
                return redirect(communication_url(channel, "queue", status, q))
    qs = PlatformMessage.objects.select_related("template", "preference")
    templates = PlatformMessageTemplate.objects.all()
    if channel:
        qs = qs.filter(template__channel=channel)
        templates = templates.filter(channel=channel)
    now = timezone.now()
    summary = qs.aggregate(queued=Count("pk", filter=Q(status="queued")),
        blocked=Count("pk", filter=Q(status="blocked")), canceled=Count("pk", filter=Q(status="canceled")),
        due=Count("pk", filter=Q(status="queued", scheduled_at__lte=now)))
    if status == "due":
        qs = qs.filter(status="queued", scheduled_at__lte=now)
    elif status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(template__title__icontains=q) | Q(subject__icontains=q) | Q(body__icontains=q))
    cancel_item = None
    if modal == "cancel":
        raw = request.GET.get("item", "")
        if raw.isascii() and raw.isdigit() and len(raw) < 19:
            cancel_item = qs.filter(pk=int(raw), status="queued").first()
        if cancel_item is None:
            modal = ""
    listing = templates.filter(title__icontains=q) if tab == "templates" else qs
    page = Paginator(listing, 25).get_page(request.GET.get("page"))
    return render(request, "platform_admin/platform_communications.html", {
        "template_form": template_form, "queue_form": queue_form, "page": page,
        "summary": summary, "channel": channel, "tab": tab, "status": status, "q": q,
        "return_url": return_url, "modal": modal, "cancel_item": cancel_item,
        "channels": [(key, label, communication_url(key, tab, status, q)) for key, label in (("", "همه کانال‌ها"), ("sms", "پیامک"), ("email", "ایمیل"))],
        "tabs": [(key, label, communication_url(channel, key, "", "")) for key, label in (("queue", "صف پیام‌ها"), ("templates", "قالب‌های پیام"))],
        "statuses": [("", "همه وضعیت‌ها"), ("queued", "در صف"), ("due", "سررسیدشده"), ("blocked", "مسدود"), ("canceled", "لغوشده")],
        "template_previews": list(queue_form.fields["template"].queryset.values("id", "channel", "subject", "body")) if modal == "queue" else [],
        "preference_channels": {str(pk): ch for pk, ch in queue_form.fields["preference"].queryset.values_list("pk", "channel")} if modal == "queue" else {},
    })


@platform_required
@require_POST
@transaction.atomic
def cancel(request, pk):
    msg = get_object_or_404(PlatformMessage.objects.select_for_update(), pk=pk)
    if msg.status == "queued":
        msg.status = "canceled"
        msg.reason = "لغو توسط مدیر"
        msg.save(update_fields=["status", "reason", "updated_at"])
    return redirect(communication_url(*communication_filters(request)))


@platform_required
@require_GET
def lifecycle(request):
    now=timezone.now()
    workflows=PlatformWorkflow.objects.all()
    rows=[{"workflow":w,"eligible":candidates(w,now).count(),"created":w.executions.count(),
           "completed":w.executions.filter(task__completed_at__isnull=False).count()} for w in workflows]
    return render(request,"platform_admin/automation_lifecycle.html",{"rows":rows,
        "tasks":CustomerSuccessTask.objects.filter(completed_at__isnull=True,kind__in=["onboarding","renewal","recovery"]).count(),
        "overdue":CustomerSuccessTask.objects.filter(completed_at__isnull=True,due_at__lte=now,kind__in=["onboarding","renewal","recovery"]).count()})
