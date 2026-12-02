from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalesLead, SalesActivity


class LeadForm(forms.ModelForm):
    class Meta:
        model = SalesLead
        fields = ("name", "phone", "source", "stage", "score", "next_followup", "loss_reason", "salon", "owner")
        labels = dict(name="نام سالن", phone="تلفن", source="منبع جذب", stage="مرحله", score="امتیاز از ۱۰۰", next_followup="پیگیری بعدی", loss_reason="دلیل عدم خرید", salon="سالن ثبت‌شده", owner="مسئول فروش")
        widgets = {"next_followup": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}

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
def sales_list(request):
    from apps.platform_admin.sales_priority import with_priority
    leads = SalesLead.objects.all()
    counts = dict(leads.order_by().values_list("stage").annotate(total=Count("pk")))
    stages = [(key, label, counts.get(key, 0)) for key, label in SalesLead._meta.get_field("stage").choices]
    q = request.GET.get("q", "").strip()[:200]
    stage = request.GET.get("stage", "")
    if q:
        leads = leads.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(source__icontains=q))
    if stage in dict(SalesLead._meta.get_field("stage").choices):
        leads = leads.filter(stage=stage)
    elif stage == "due":
        leads = leads.filter(next_followup__lte=timezone.now()).exclude(stage__in=["won", "lost"])
    elif stage:
        leads = leads.none()
    responsible = request.GET.get("responsible", "")
    if responsible == "unassigned":
        leads = leads.filter(owner__isnull=True)
    elif responsible == "me":
        leads = leads.filter(owner=request.user)
    elif responsible:
        responsible = ""
    sort = request.GET.get("sort", "")
    leads = with_priority(leads)
    if sort == "priority":
        leads = leads.order_by("-priority_score", "-created_at", "-pk")
    else:
        sort = ""
    page = Paginator(leads.select_related("salon", "owner"), 25).get_page(request.GET.get("page"))
    return render(request, "platform_admin/sales_list.html", {"page": page, "stages": stages, "q": q, "stage": stage, "responsible": responsible, "sort": sort})


@platform_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def sales_edit(request, pk=None):
    from apps.platform_admin.sales_priority import priority_details
    lead = get_object_or_404(SalesLead.objects.select_for_update() if request.method == "POST" else SalesLead.objects.all(), pk=pk) if pk else SalesLead(owner=request.user)
    previous_owner_id = lead.owner_id
    previous_stage = lead.stage
    form = LeadForm(request.POST if request.method == "POST" and request.POST.get("action") != "activity" else None, instance=lead)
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
            return redirect("platform_admin:sales_edit", pk=lead.pk)
    return render(request, "platform_admin/sales_edit.html", {"form": form, "activity": activity, "lead": lead, "activities": lead.activities.all()[:100] if pk else [], "priority": priority_details(lead) if pk else None})

@platform_required
@require_http_methods(["GET"])
def sales_board(request):
    columns = []
    for key, label in SalesLead._meta.get_field("stage").choices:
        qs = SalesLead.objects.filter(stage=key).order_by("-updated_at", "-pk")
        columns.append({"key": key, "label": label, "count": qs.count(), "leads": list(qs[:50])})
    return render(request, "platform_admin/sales_board.html", {"columns": columns, "choices": SalesLead._meta.get_field("stage").choices})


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
@require_http_methods(["GET"])
def sales_calendar(request):
    from datetime import date, timedelta
    today = timezone.localdate()
    try:
        start = date.fromisoformat(request.GET.get("week", today.isoformat()))
        if not 1900 <= start.year <= 2100:
            raise ValueError("unsupported calendar year")
        start -= timedelta(days=(start.weekday()+2)%7)
        end = start + timedelta(days=7)
        previous = start - timedelta(days=7)
    except (ValueError, OverflowError):
        start = today - timedelta(days=(today.weekday()+2)%7)
        end = start + timedelta(days=7)
        previous = start - timedelta(days=7)
    active = SalesLead.objects.exclude(stage__in=["won", "lost"]).filter(next_followup__isnull=False)
    events = active.filter(next_followup__date__gte=start, next_followup__date__lt=end).order_by("next_followup", "pk")
    days = [{"date": start+timedelta(days=i), "leads": []} for i in range(7)]
    for lead in events:
        index = (timezone.localtime(lead.next_followup).date()-start).days
        if 0 <= index < 7:
            days[index]["leads"].append(lead)
    overdue = active.filter(next_followup__lt=timezone.now()).order_by("next_followup", "pk")
    return render(request, "platform_admin/sales_calendar.html", {"days": days, "today": today, "previous": previous, "next": end, "overdue_count": overdue.count(), "overdue": overdue[:30]})


@platform_required
@require_http_methods(["GET"])
def sales_dashboard(request):
    from apps.platform_admin.sales_metrics import sales_metrics
    days = request.GET.get("days", "30")
    days = int(days) if days in {"7", "30", "90"} else 30
    return render(request, "platform_admin/sales_dashboard.html", sales_metrics(days=days))
