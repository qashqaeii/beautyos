"""Internal communication preparation. No live provider or outbound network calls."""
from django import forms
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
    user = forms.ModelChoiceField(queryset=get_user_model().objects.filter(is_active=True), label="کاربر")
    channel = forms.ChoiceField(choices=[("sms","پیامک"),("email","ایمیل")],label="کانال")
    destination = forms.CharField(max_length=254,label="مقصد (برای پیامک شماره حساب)")
    opted_in = forms.BooleanField(required=False,label="رضایت صریح ثبت‌شده")
    evidence = forms.CharField(max_length=500,label="مستند رضایت یا لغو دریافت")
    def clean(self):
        data=super().clean()
        if data.get("channel")=="sms" and data.get("user"):
            data["destination"]=data["user"].phone
        elif data.get("channel")=="email" and data.get("destination"):
            try:
                validate_email(data["destination"])
            except ValidationError:
                self.add_error("destination","ایمیل نامعتبر است.")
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
    def clean(self):
        data=super().clean()
        if data.get("channel")=="email" and not data.get("subject","").strip():
            self.add_error("subject","موضوع ایمیل الزامی است.")
        return data


class QueueForm(forms.Form):
    preference=forms.ModelChoiceField(queryset=PlatformContactPreference.objects.filter(opted_in=True,user__is_active=True),label="مخاطب دارای رضایت")
    template=forms.ModelChoiceField(queryset=PlatformMessageTemplate.objects.all(),label="قالب")
    scheduled_at=forms.DateTimeField(label="زمان برنامه‌ریزی",widget=forms.DateTimeInput(attrs={"type":"datetime-local"}))
    def clean_scheduled_at(self):
        value=self.cleaned_data["scheduled_at"]
        if value<=timezone.now():
            raise forms.ValidationError("زمان باید در آینده باشد.")
        return value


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
    form=PreferenceForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        set_preference(actor=request.user,**form.cleaned_data)
        return redirect("platform_admin:communication_preferences")
    return render(request,"platform_admin/communication_preferences.html",{"form":form,
        "page":Paginator(PlatformContactPreference.objects.select_related("user").order_by("-updated_at","pk"),25).get_page(request.GET.get("page"))})


@platform_required
@require_http_methods(["GET","POST"])
def desk(request):
    action=request.POST.get("action")
    template_form=TemplateForm(request.POST if action=="template" else None)
    queue_form=QueueForm(request.POST if action=="queue" else None)
    if request.method=="POST":
        if action=="template" and template_form.is_valid():
            template_form.save()
            return redirect("platform_admin:platform_communications")
        if action=="queue" and queue_form.is_valid():
            try:
                queue_message(actor=request.user,**queue_form.cleaned_data)
            except ValidationError as exc:
                queue_form.add_error(None,exc)
            else:
                return redirect("platform_admin:platform_communications")
    channel=request.GET.get("channel","")
    qs=PlatformMessage.objects.select_related("template","preference")
    if channel in ("sms","email"):
        qs=qs.filter(template__channel=channel)
    else:
        channel=""
    summary=qs.aggregate(queued=Count("pk",filter=Q(status="queued")),blocked=Count("pk",filter=Q(status="blocked")),
        canceled=Count("pk",filter=Q(status="canceled")),due=Count("pk",filter=Q(status="queued",scheduled_at__lte=timezone.now())))
    return render(request,"platform_admin/platform_communications.html",{"template_form":template_form,"queue_form":queue_form,
        "templates":PlatformMessageTemplate.objects.all()[:25],"page":Paginator(qs,25).get_page(request.GET.get("page")),
        "summary":summary,"channel":channel})


@platform_required
@require_POST
@transaction.atomic
def cancel(request,pk):
    msg=get_object_or_404(PlatformMessage.objects.select_for_update(),pk=pk)
    if msg.status=="queued":
        msg.status="canceled"
        msg.reason="لغو توسط مدیر"
        msg.save(update_fields=["status","reason","updated_at"])
    return redirect("platform_admin:platform_communications")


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
