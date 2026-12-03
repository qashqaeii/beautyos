from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Q, Count, OuterRef, Subquery, Case, When, Value, BooleanField
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalesLead, SalesActivity


class JalaliFollowupWidget(forms.MultiWidget):
    def __init__(self):
        from apps.core.widgets import JalaliDateWidget
        super().__init__([JalaliDateWidget(attrs={"portal_target":"#lead-create-dialog"}), forms.TimeInput(format="%H:%M", attrs={"type":"time","aria-label":"ساعت پیگیری"})])

    def decompress(self, value):
        if not value:
            return [None,None]
        if timezone.is_aware(value):
            value=timezone.localtime(value)
        return [value.date(),value.time()]


class JalaliFollowupField(forms.MultiValueField):
    def __init__(self, **kwargs):
        super().__init__(fields=(forms.DateField(required=False),forms.TimeField(required=False)),
            require_all_fields=False,widget=JalaliFollowupWidget(),**kwargs)

    def compress(self, values):
        from datetime import datetime
        if not values or not any(values):
            return None
        if len(values)!=2 or not all(values):
            raise forms.ValidationError("تاریخ و ساعت پیگیری را کامل وارد کنید.")
        return forms.DateTimeField().clean(datetime.combine(*values))


class LeadForm(forms.ModelForm):
    next_followup = JalaliFollowupField(required=False,label="پیگیری بعدی (شمسی)")
    class Meta:
        model = SalesLead
        fields = ("name", "phone", "source", "stage", "score", "next_followup", "loss_reason", "salon", "owner")
        labels = dict(name="نام سالن", phone="تلفن", source="منبع جذب", stage="مرحله", score="امتیاز از ۱۰۰", next_followup="پیگیری بعدی", loss_reason="دلیل عدم خرید", salon="سالن ثبت‌شده", owner="مسئول فروش")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["owner"].queryset = get_user_model().objects.filter(is_active=True, is_superuser=True).order_by("full_name", "pk")
        self.fields["owner"].required = False

    def clean(self):
        data = super().clean()
        if data.get("stage") == "lost" and not (data.get("loss_reason") or "").strip():
            self.add_error("loss_reason", "دلیل عدم خرید را ثبت کنید.")
        return data


class ActivityForm(forms.ModelForm):
    class Meta:
        model = SalesActivity
        fields = ("kind", "note")
        labels = {"kind": "نوع ارتباط", "note": "شرح پیگیری"}


@platform_required
@require_http_methods(["GET"])
def sales_list(request):
    from urllib.parse import urlencode
    from datetime import timedelta
    from apps.platform_admin.sales_priority import with_priority
    now = timezone.now()
    base = SalesLead.objects.all()
    open_q = ~Q(stage__in=("won", "lost"))
    scored = with_priority(base, now=now)
    counts = dict(base.order_by().values_list("stage").annotate(total=Count("pk")))
    english = {"new":"New Lead","contacted":"Contacted","demo":"Product Demo",
               "trial":"Free Trial","won":"Closed Won","lost":"Closed Lost"}
    stages = [{"key":key,"label":label,"english":english.get(key,key),"count":counts.get(key,0)}
              for key,label in SalesLead._meta.get_field("stage").choices]
    kpis = [
        {"label":"Total Leads","fa":"کل سرنخ‌ها","count":sum(counts.values()),"icon":"users-round","query":""},
        {"label":"New Leads","fa":"سرنخ جدید · ۷ روز","count":base.filter(created_at__gte=now-timedelta(days=7),created_at__lte=now).count(),"icon":"user-plus","query":"recent=1"},
        {"label":"Hot Leads","fa":"امتیاز دستی ۷۵ به بالا · باز","count":base.filter(open_q,score__gte=75).count(),"icon":"flame","query":"temperature=hot"},
        {"label":"Overdue Follow-ups","fa":"پیگیری سررسیدشده","count":base.filter(open_q,next_followup__lte=now).count(),"icon":"calendar-clock","query":"stage=due"},
        {"label":"Trial Leads","fa":"مرحله آزمایشی","count":counts.get("trial",0),"icon":"hourglass","query":"stage=trial"},
        {"label":"Closed Won","fa":"مرحله فروش موفق","count":counts.get("won",0),"icon":"trophy","query":"stage=won"},
    ]
    q = request.GET.get("q", "").strip()[:200]
    stage = request.GET.get("stage", "")
    responsible = request.GET.get("responsible", "")
    sort = request.GET.get("sort", "")
    temperature = request.GET.get("temperature", "")
    source = request.GET.get("source", "").strip()[:120]
    recent = request.GET.get("recent", "") == "1"
    if stage not in ("", "due", "unscheduled", *english):
        stage = ""
    if responsible not in ("", "me", "unassigned"):
        responsible = ""
    if sort not in ("", "priority", "score", "followup"):
        sort = ""
    bands = {"hot":(75,100),"warm":(50,74),"cold":(25,49),"low":(0,24)}
    if temperature not in bands:
        temperature = ""
    leads = scored
    if q:
        leads = leads.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(source__icontains=q))
    if stage == "due":
        leads = leads.filter(open_q,next_followup__lte=now)
    elif stage == "unscheduled":
        leads = leads.filter(open_q,next_followup__isnull=True)
    elif stage:
        leads = leads.filter(stage=stage)
    if responsible == "me":
        leads = leads.filter(owner=request.user)
    elif responsible == "unassigned":
        leads = leads.filter(owner__isnull=True)
    if temperature:
        leads = leads.filter(open_q,score__range=bands[temperature])
    if source:
        leads = leads.filter(source=source)
    if recent:
        leads = leads.filter(created_at__gte=now-timedelta(days=7),created_at__lte=now)
    last_contact = SalesActivity.objects.filter(lead_id=OuterRef("pk"),kind__in=("call","meeting")).order_by("-created_at","-pk")
    leads = leads.annotate(last_contact=Subquery(last_contact.values("created_at")[:1]),
        followup_due=Case(When(open_q & Q(next_followup__lte=now),then=Value(True)),default=Value(False),output_field=BooleanField()))
    if sort == "priority":
        leads = leads.order_by("-priority_score","-created_at","-pk")
    elif sort == "score":
        leads = leads.order_by("-score","-created_at","-pk")
    elif sort == "followup":
        from django.db.models import F
        leads = leads.order_by(F("next_followup").asc(nulls_last=True),"-pk")
    else:
        leads = leads.order_by("-created_at","-pk")
    page = Paginator(leads.select_related("salon","owner"),25).get_page(request.GET.get("page"))
    for lead in page:
        lead.temperature = "closed" if lead.stage in ("won","lost") else next(
            (key for key,(low,high) in bands.items() if low <= lead.score <= high),"low")
    params = {"q":q,"stage":stage,"responsible":responsible,"sort":sort,
              "temperature":temperature,"source":source,"recent":"1" if recent else ""}
    return render(request,"platform_admin/sales_list.html",{
        "page":page,"stages":stages,"kpis":kpis,**params,
        "filter_query":urlencode({k:x for k,x in params.items() if x}),
        "filtered":any(params.values()),
        "sources":base.exclude(source="").order_by("source").values_list("source",flat=True).distinct(),
    })


@platform_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def sales_edit(request, pk=None):
    from apps.platform_admin.sales_priority import priority_details
    lead = get_object_or_404(SalesLead.objects.select_for_update() if request.method == "POST" else SalesLead.objects.all(), pk=pk) if pk else SalesLead(owner=request.user)
    if not pk and request.method == "GET":
        requested_stage = request.GET.get("stage", "")
        if requested_stage in dict(SalesLead._meta.get_field("stage").choices) and requested_stage not in ("won","lost"):
            lead.stage = requested_stage
    modal = not pk and request.headers.get("X-Lead-Modal") == "1"
    previous_owner_id = lead.owner_id
    previous_stage = lead.stage
    form = LeadForm(request.POST if request.method == "POST" and request.POST.get("action") != "activity" else None, instance=lead)
    if not modal:
        form.fields["next_followup"].widget.widgets[0].attrs["portal_target"] = "body"
    activity = ActivityForm(request.POST if request.method == "POST" and request.POST.get("action") == "activity" else None)
    if request.method == "POST":
        if request.POST.get("action") == "activity":
            if not pk:
                return redirect("platform_admin:sales_new")
            if activity.is_valid():
                obj = activity.save(commit=False)
                obj.lead = lead
                obj.author = request.user
                obj.save()
                return redirect("platform_admin:sales_edit", pk=lead.pk)
        elif form.is_valid():
            lead = form.save()
            if previous_owner_id != lead.owner_id:
                SalesActivity.objects.create(lead=lead, author=request.user, kind="note", note=f"تغییر مسئول فروش: {previous_owner_id or '—'} ← {lead.owner_id or '—'}")
            if pk and previous_stage != lead.stage:
                SalesActivity.objects.create(lead=lead, author=request.user, kind="note", note=f"تغییر مرحله: {dict(SalesLead._meta.get_field('stage').choices)[previous_stage]} ← {lead.get_stage_display()}")
            if modal:
                return JsonResponse({"saved": True, "url": reverse("platform_admin:sales_edit", kwargs={"pk":lead.pk})})
            if not pk:
                return redirect("platform_admin:sales_list")
            return redirect("platform_admin:sales_edit", pk=lead.pk)
    if not pk:
        return render(request, "platform_admin/_lead_create_form.html" if modal else "platform_admin/sales_new.html",
                      {"form":form}, status=422 if request.method=="POST" else 200)
    return render(request, "platform_admin/sales_edit.html", {"form": form, "activity": activity, "lead": lead, "activities": lead.activities.all()[:100] if pk else [], "priority": priority_details(lead) if pk else None})

@platform_required
@require_http_methods(["GET"])
def sales_board(request):
    from datetime import timedelta
    from urllib.parse import urlencode
    from apps.platform_admin.sales_priority import with_priority
    now = timezone.now()
    base = SalesLead.objects.all()
    q = request.GET.get("q","").strip()[:200]
    responsible = request.GET.get("responsible","")
    source = request.GET.get("source","").strip()[:120]
    temperature = request.GET.get("temperature","")
    followup = request.GET.get("followup","")
    closed = request.GET.get("closed","") == "1"
    if responsible not in ("","me","unassigned"):
        responsible = ""
    if temperature not in ("","hot","warm","cold","low"):
        temperature = ""
    if followup not in ("","due","unscheduled","stale"):
        followup = ""
    choices = SalesLead._meta.get_field("stage").choices
    english = {"new":"New Lead","contacted":"Contacted","demo":"Product Demo",
               "trial":"Free Trial","won":"Closed Won","lost":"Closed Lost"}
    icons = {"new":"user-plus","contacted":"phone-call","demo":"presentation",
             "trial":"hourglass","won":"trophy","lost":"circle-x"}
    contacts = SalesActivity.objects.filter(lead_id=OuterRef("pk"),kind__in=("call","meeting"),
        created_at__lte=now).order_by("-created_at","-pk")
    transitions = SalesActivity.objects.filter(lead_id=OuterRef("pk"),kind="note",
        note__startswith="تغییر مرحله:",created_at__lte=now).order_by("-created_at","-pk")
    leads = with_priority(base,now=now).annotate(last_contact=Subquery(contacts.values("created_at")[:1]),
        last_transition=Subquery(transitions.values("created_at")[:1]))
    open_q = ~Q(stage__in=("won","lost"))
    cutoff = now-timedelta(days=7)
    stale_q = open_q & Q(created_at__lte=cutoff) & (Q(last_contact__isnull=True)|Q(last_contact__lte=cutoff))
    if q:
        leads=leads.filter(Q(name__icontains=q)|Q(phone__icontains=q)|Q(source__icontains=q))
    if responsible == "me":
        leads=leads.filter(owner=request.user)
    elif responsible == "unassigned":
        leads=leads.filter(owner__isnull=True)
    if source:
        leads=leads.filter(source=source)
    bands={"hot":(75,100),"warm":(50,74),"cold":(25,49),"low":(0,24)}
    if temperature:
        leads=leads.filter(open_q,score__range=bands[temperature])
    if followup == "due":
        leads=leads.filter(open_q,next_followup__lte=now)
    elif followup == "unscheduled":
        leads=leads.filter(open_q,next_followup__isnull=True)
    elif followup == "stale":
        leads=leads.filter(stale_q)
    columns=[]
    for key,label in choices:
        qs=leads.filter(stage=key).select_related("owner","salon").order_by("-priority_score","-updated_at","-pk")
        count=qs.count()
        cards=list(qs[:50]) if closed or key not in ("won","lost") else []
        for lead in cards:
            lead.temperature="closed" if key in ("won","lost") else next(
                (name for name,(lo,hi) in bands.items() if lo<=lead.score<=hi),"low")
            lead.followup_due=key not in ("won","lost") and bool(lead.next_followup and lead.next_followup<=now)
            lead.stale=key not in ("won","lost") and lead.created_at<=cutoff and (not lead.last_contact or lead.last_contact<=cutoff)
            # Only known stage transitions or the original new stage have a defensible timestamp.
            entered=lead.last_transition or (lead.created_at if key=="new" else None)
            lead.stage_age=max(0,(now-entered).days) if entered else None
        columns.append({"key":key,"label":label,"english":english.get(key,key),"icon":icons.get(key,"circle"),
            "count":count,"leads":cards,"closed":key in ("won","lost")})
    params={"q":q,"responsible":responsible,"source":source,"temperature":temperature,"followup":followup}
    query=urlencode({k:x for k,x in params.items() if x})
    return render(request,"platform_admin/sales_board.html",{
        "columns":columns,"choices":choices,**params,"closed":closed,"query":query,
        "filtered":any(params.values()),"open_count":leads.filter(open_q).count(),
        "due_count":leads.filter(open_q,next_followup__lte=now).count(),"stale_count":leads.filter(stale_q).count(),
        "sources":base.exclude(source="").order_by("source").values_list("source",flat=True).distinct(),
    })


@platform_required
@require_http_methods(["POST"])
def sales_move(request, pk):
    from django.db import transaction
    from django.http import HttpResponseBadRequest
    stage = request.POST.get("stage", "")
    choices = dict(SalesLead._meta.get_field("stage").choices)
    if stage not in choices:
        return HttpResponseBadRequest("مرحله نامعتبر")
    with transaction.atomic():
        lead = get_object_or_404(SalesLead.objects.select_for_update(), pk=pk)
        reason = request.POST.get("loss_reason", "").strip()
        if stage == "lost" and not (reason or lead.loss_reason):
            return HttpResponseBadRequest("دلیل عدم خرید الزامی است.")
        if len(reason) > 250:
            return HttpResponseBadRequest("دلیل عدم خرید بیش از حد طولانی است.")
        if lead.stage != stage:
            previous = lead.get_stage_display()
            lead.stage = stage
            lead.loss_reason = (reason or lead.loss_reason) if stage == "lost" else ""
            lead.save(update_fields=["stage", "loss_reason", "updated_at"])
            SalesActivity.objects.create(lead=lead, author=request.user, kind="note", note=f"تغییر مرحله: {previous} ← {choices[stage]}")
    return redirect("platform_admin:sales_board")


@platform_required
@require_http_methods(["GET", "POST"])
def sales_calendar(request):
    from apps.platform_admin.sales_scheduling import calendar_workspace
    return calendar_workspace(request)


@platform_required
@require_http_methods(["GET"])
def sales_dashboard(request):
    from apps.platform_admin.sales_metrics import sales_metrics
    days = request.GET.get("days", "30")
    days = int(days) if days in {"7", "30", "90"} else 30
    return render(request, "platform_admin/sales_dashboard.html", sales_metrics(days=days))
