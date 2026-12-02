"""Operational support metrics: elapsed hours, explicit observation coverage."""
from datetime import timedelta
from django import forms
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count,Q
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from django.http import HttpResponseBadRequest
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SupportTicket,SupportKnowledge
from apps.website.models import ContactInquiry

TARGETS={"urgent":2,"high":8,"normal":24}


def staff():
    return get_user_model().objects.filter(is_active=True,is_superuser=True).order_by("full_name","pk")


def sla_status(ticket,now):
    deadline=ticket.created_at+timedelta(hours=TARGETS[ticket.priority])
    if ticket.first_staff_reply_at:
        return "met" if ticket.first_staff_reply_at<=deadline else "late"
    if ticket.status in ("resolved","closed"):
        return "unknown"
    return "overdue" if now>deadline else "pending"


@platform_required
@require_GET
def dashboard(request):
    now=timezone.now()
    qs=SupportTicket.objects.select_related("salon","assigned_to").order_by("-last_activity_at","-pk")
    open_qs=qs.filter(status__in=["open","in_progress"])
    counts={"met":0,"late":0,"unknown":0,"overdue":0,"pending":0}
    recent=qs.filter(created_at__gte=now-timedelta(days=30),created_at__lte=now)
    for ticket in recent.iterator():
        counts[sla_status(ticket,now)]+=1
    labels={"met":"در مهلت","late":"پاسخ دیرهنگام","unknown":"نامشخص","overdue":"سررسید گذشته","pending":"در مهلت انتظار"}
    team=list(staff().annotate(open_work=Count("assigned_platform_tickets",filter=Q(assigned_platform_tickets__status__in=["open","in_progress"]))))
    page=Paginator(open_qs,25).get_page(request.GET.get("page"))
    rows=[{"ticket":ticket,"sla":labels[sla_status(ticket,now)]} for ticket in page]
    return render(request,"platform_admin/support_center.html",{"open_count":open_qs.count(),"unassigned":open_qs.filter(assigned_to__isnull=True).count(),
        "inquiries":ContactInquiry.objects.exclude(status="closed").count(),"rows":rows,"page":page,"staff":staff(),"team":team,
        "sla":[(labels[key],n) for key,n in counts.items()],"targets":TARGETS})


@platform_required
@require_POST
@transaction.atomic
def assign(request,ticket_id):
    ticket=get_object_or_404(SupportTicket.objects.select_for_update(),pk=ticket_id)
    raw=request.POST.get("owner","")
    if raw:
        if not raw.isascii() or not raw.isdigit() or len(raw)>18:
            return HttpResponseBadRequest("مسئول نامعتبر است.")
        owner=staff().filter(pk=int(raw)).first()
        if not owner:
            return HttpResponseBadRequest("مسئول نامعتبر است.")
    else:
        owner=None
    ticket.assigned_to=owner
    ticket.save(update_fields=["assigned_to","updated_at"])
    return redirect("platform_admin:support_center")


class KnowledgeForm(forms.ModelForm):
    class Meta:
        model=SupportKnowledge
        fields=("title","kind","body","is_active")
        labels={"title":"عنوان","kind":"نوع","body":"پاسخ یا راهنما","is_active":"آماده استفاده داخلی"}


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def knowledge(request,pk=None):
    item=get_object_or_404(SupportKnowledge.objects.select_for_update(),pk=pk) if pk else None
    form=KnowledgeForm(request.POST if request.method=="POST" else None,instance=item)
    if request.method=="POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:support_knowledge")
    qs=SupportKnowledge.objects.all()
    kind=request.GET.get("kind","")
    q=request.GET.get("q","").strip()[:100]
    if kind in ("guide","faq"):
        qs=qs.filter(kind=kind)
    if q:
        qs=qs.filter(Q(title__icontains=q)|Q(body__icontains=q))
    return render(request,"platform_admin/support_knowledge.html",{"form":form,"page":Paginator(qs,25).get_page(request.GET.get("page")),"kind":kind,"q":q})
