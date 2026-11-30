from django import forms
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
        fields = ("name", "phone", "source", "stage", "score", "next_followup", "loss_reason", "salon")
        labels = dict(name="نام سالن", phone="تلفن", source="منبع جذب", stage="مرحله", score="امتیاز از ۱۰۰", next_followup="پیگیری بعدی", loss_reason="دلیل عدم خرید", salon="سالن ثبت‌شده")
        widgets = {"next_followup": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}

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
    leads = SalesLead.objects.all()
    counts = dict(leads.values_list("stage").annotate(total=Count("pk")))
    stages = [(key, label, counts.get(key, 0)) for key, label in SalesLead._meta.get_field("stage").choices]
    q = request.GET.get("q", "").strip()[:200]
    stage = request.GET.get("stage", "")
    if q:
        leads = leads.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(source__icontains=q))
    if stage in counts:
        leads = leads.filter(stage=stage)
    elif stage == "due":
        leads = leads.filter(next_followup__lte=timezone.now()).exclude(stage__in=["won", "lost"])
    elif stage:
        leads = leads.none()
    page = Paginator(leads.select_related("salon", "owner"), 25).get_page(request.GET.get("page"))
    return render(request, "platform_admin/sales_list.html", {"page": page, "stages": stages, "q": q, "stage": stage})


@platform_required
@require_http_methods(["GET", "POST"])
def sales_edit(request, pk=None):
    lead = get_object_or_404(SalesLead, pk=pk) if pk else SalesLead(owner=request.user)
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
            return redirect("platform_admin:sales_edit", pk=lead.pk)
    return render(request, "platform_admin/sales_edit.html", {"form": form, "activity": activity, "lead": lead, "activities": lead.activities.all()[:100] if pk else []})
