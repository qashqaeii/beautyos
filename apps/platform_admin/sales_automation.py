"""Schedule internal sales follow-ups without replacing operator decisions."""
from datetime import timedelta
from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalesLead, SalesActivity

OPEN_STAGES = ("new", "contacted", "demo", "trial")
NOTE_PREFIX = "اتوماسیون فروش: زمان پیگیری داخلی تنظیم شد"


def unscheduled_leads(*, now, stage="", min_age_days=1):
    qs = SalesLead.objects.filter(stage__in=OPEN_STAGES, next_followup__isnull=True,
        created_at__lte=now-timedelta(days=min_age_days)).filter(Q(salon__isnull=True)|Q(salon__is_active=True))
    if stage:
        qs = qs.filter(stage=stage)
    return qs


def schedule_followups(*, apply=False, actor=None, stage="", min_age_days=1, due_days=1, limit=50, owner=None):
    if stage not in ("", *OPEN_STAGES) or not 0<=min_age_days<=365 or not 0<=due_days<=30 or not 1<=limit<=100:
        raise ValueError("Invalid sales automation parameters")
    now = timezone.now()
    qs = unscheduled_leads(now=now, stage=stage, min_age_days=min_age_days)
    result = {"eligible":qs.count(),"scheduled":0,"preview":not apply,"limit":limit}
    if not apply:
        return result
    with transaction.atomic():
        assigned = get_user_model().objects.filter(pk=getattr(owner,"pk",None),is_active=True,is_superuser=True).first()
        ids=list(qs.order_by("created_at","pk").values_list("pk",flat=True)[:limit])
        for pk in ids:
            lead=SalesLead.objects.select_for_update().filter(pk=pk).first()
            if not lead or not unscheduled_leads(now=now,stage=stage,min_age_days=min_age_days).filter(pk=pk).exists():
                continue
            lead.next_followup=now+timedelta(days=due_days)
            fields=["next_followup","updated_at"]
            if assigned and lead.owner_id is None:
                lead.owner=assigned
                fields.append("owner")
            lead.save(update_fields=fields)
            SalesActivity.objects.create(lead=lead,kind="note",author=actor,
                note=f"{NOTE_PREFIX}؛ موعد: {due_days} روز؛ بدون ارسال پیام یا تغییر مرحله.")
            result["scheduled"]+=1
    return result


class FollowupForm(forms.Form):
    stage=forms.ChoiceField(label="مرحله فروش",required=False,choices=[("","همه مراحل باز")]+[(k,v) for k,v in SalesLead._meta.get_field("stage").choices if k in OPEN_STAGES])
    min_age_days=forms.IntegerField(label="حداقل عمر سرنخ (روز)",min_value=0,max_value=365,initial=1)
    due_days=forms.IntegerField(label="مهلت پیگیری (روز)",min_value=0,max_value=30,initial=1)
    limit=forms.IntegerField(label="حداکثر تعداد هر اجرا",min_value=1,max_value=100,initial=50)
    owner=forms.ModelChoiceField(label="مسئول پیشنهادی برای سرنخ بدون مسئول",required=False,queryset=get_user_model().objects.none())

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["owner"].queryset=get_user_model().objects.filter(is_active=True,is_superuser=True).order_by("full_name","pk")
        for field in self.fields.values():
            field.widget.attrs["class"]="input-field"


@platform_required
@require_http_methods(["GET","POST"])
def desk(request):
    form=FollowupForm(request.POST if request.method=="POST" else None)
    result=None
    if request.method=="POST" and form.is_valid():
        action=request.POST.get("action")
        if action in ("preview","apply"):
            result=schedule_followups(apply=action=="apply",actor=request.user,**form.cleaned_data)
        else:
            form.add_error(None,"عملیات نامعتبر است.")
    now=timezone.now()
    open_leads=SalesLead.objects.filter(stage__in=OPEN_STAGES)
    return render(request,"platform_admin/sales_automation.html",{
        "form":form,"result":result,
        "unscheduled":unscheduled_leads(now=now,min_age_days=0).count(),
        "overdue":open_leads.filter(next_followup__lte=now).count(),
        "unassigned":open_leads.filter(owner__isnull=True).count(),
        "history":SalesActivity.objects.filter(kind="note",note__startswith=NOTE_PREFIX).select_related("lead","author")[:30]})
