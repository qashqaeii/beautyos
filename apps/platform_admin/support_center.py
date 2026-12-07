"""Operational support metrics: elapsed hours, explicit observation coverage."""
from datetime import timedelta
from urllib.parse import urlencode
from django import forms
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count,Q
from django.db.models.functions import TruncDate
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


def response_minutes(tickets, field, now):
    values = [(getattr(t, field)-t.created_at).total_seconds()/60
              for t in tickets if getattr(t, field) and t.created_at <= getattr(t, field) <= now]
    return round(sum(values)/len(values)) if values else None, len(values)


@platform_required
@require_GET
def dashboard(request):
    now=timezone.now()
    qs=SupportTicket.objects.select_related("salon","assigned_to").order_by("-last_activity_at","-pk")
    open_qs=qs.filter(status__in=["open","in_progress"])
    counts={"met":0,"late":0,"unknown":0,"overdue":0,"pending":0}
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in ("7", "30", "90") else 30
    today = timezone.localdate(now)
    start = today - timedelta(days=days-1)
    recent_qs = qs.filter(created_at__date__gte=start, created_at__lte=now)
    recent = list(recent_qs)
    daily = {row["day"]: row["total"] for row in recent_qs.order_by().annotate(
        day=TruncDate("created_at", tzinfo=timezone.get_current_timezone())
    ).values("day").annotate(total=Count("pk"))}
    dates = [start + timedelta(days=i) for i in range(days)]
    series = [daily.get(day, 0) for day in dates]
    maximum = max([1] + series)
    chart_points = " ".join(f"{20+i*560/(days-1):.2f},{126-n*106/maximum:.2f}" for i,n in enumerate(series))
    resolved_count = qs.filter(first_resolved_at__date__gte=start, first_resolved_at__lte=now).count()
    for ticket in recent:
        counts[sla_status(ticket,now)]+=1
    labels={"met":"در مهلت","late":"پاسخ دیرهنگام","unknown":"نامشخص","overdue":"سررسید گذشته","pending":"در مهلت انتظار"}
    first, first_n=response_minutes(recent,"first_staff_reply_at",now)
    resolution, resolution_n=response_minutes(recent,"first_resolved_at",now)
    evaluated=counts["met"]+counts["late"]+counts["overdue"]
    compliance=round(100*counts["met"]/evaluated,1) if evaluated else None
    all_open=list(open_qs)
    overdue=sum(sla_status(t,now)=="overdue" for t in all_open)
    urgent=sum(t.priority=="urgent" for t in all_open)
    waiting=sum(t.first_staff_reply_at is None for t in all_open)
    unassigned=sum(t.assigned_to_id is None for t in all_open)
    inquiries=ContactInquiry.objects.exclude(status="closed").count()
    scope=request.GET.get("scope","")
    if scope not in ("urgent","overdue","unassigned","waiting"):
        scope=""
    q=request.GET.get("q","").strip()[:80]
    priority=request.GET.get("priority","")
    if priority not in TARGETS:
        priority=""
    owner=request.GET.get("owner","")
    if not (owner.isascii() and owner.isdigit() and len(owner)<19):
        owner=""
    filtered=[t for t in all_open if
        (not q or q.casefold() in (t.title+" "+t.salon.name).casefold()) and
        (not priority or t.priority==priority) and
        (not owner or t.assigned_to_id==int(owner)) and
        (not scope or (scope=="urgent" and t.priority=="urgent") or
         (scope=="overdue" and sla_status(t,now)=="overdue") or
         (scope=="unassigned" and t.assigned_to_id is None) or
         (scope=="waiting" and t.first_staff_reply_at is None))]
    def queue_key(t):
        return (sla_status(t,now)!="overdue", {"urgent":0,"high":1,"normal":2}.get(t.priority,3),
                t.created_at, t.pk)
    filtered.sort(key=queue_key)
    page=Paginator(filtered,25).get_page(request.GET.get("page"))
    rows=[]
    for ticket in page:
        state=sla_status(ticket,now)
        deadline=ticket.created_at+timedelta(hours=TARGETS[ticket.priority])
        minutes=int(abs((deadline-now).total_seconds())/60)
        rows.append({"ticket":ticket,"sla":labels[state],"state":state,"minutes":minutes,
                     "near":state=="pending" and minutes<=60})
    team=list(staff().annotate(open_work=Count("assigned_platform_tickets",filter=Q(assigned_platform_tickets__status__in=["open","in_progress"]))))
    max_work=max((p.open_work for p in team),default=0)
    for person in team:
        person.work_percent=round(100*person.open_work/max_work) if max_work else 0
    return render(request,"platform_admin/support_center.html",{
        "days": days, "new_count": len(recent), "resolved_count": resolved_count,
        "chart_points": chart_points, "chart_max": maximum, "chart_has_activity": any(series),
        "chart_ticks": [dates[i] for i in (0,(days-1)//4,(days-1)//2,3*(days-1)//4,days-1)],
        "open_only": sum(t.status == "open" for t in all_open), "in_progress": sum(t.status == "in_progress" for t in all_open),
        "open_count":len(all_open),"unassigned":unassigned,"inquiries":inquiries,"rows":rows,"page":page,"staff":staff(),"team":team,
        "sla":[(labels[key],n) for key,n in counts.items()],"targets":TARGETS,"overdue":overdue,"urgent":urgent,"waiting":waiting,
        "first":first,"first_n":first_n,"resolution":resolution,"resolution_n":resolution_n,
        "compliance":compliance,"evaluated":evaluated,"scope":scope,"q":q,"priority":priority,"owner":owner,
        "priorities":SupportTicket.Priority.choices,"page_query":urlencode({"scope":scope,"q":q,"priority":priority,"owner":owner,"days":days})})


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
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.error_messages.update({'required': 'تکمیل این فیلد الزامی است.', 'invalid': 'مقدار معتبر نیست.'})
        self.fields['body'].widget.attrs.update({'rows': 6, 'placeholder': 'متن راهنما یا پاسخ آماده...'})
        self.fields['title'].widget.attrs['placeholder'] = 'عنوان محتوا'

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
    state = request.GET.get("state", "")
    if state in ("active", "draft"):
        qs = qs.filter(is_active=state == "active")
    else:
        state = ""
    preview = None
    raw = request.GET.get("preview", "")
    if raw.isascii() and raw.isdigit() and len(raw) < 19:
        preview = get_object_or_404(SupportKnowledge, pk=int(raw))
    params = urlencode({"kind":kind,"q":q,"state":state})
    return render(request,"platform_admin/support_knowledge.html",{
        "form":form,"page":Paginator(qs,24).get_page(request.GET.get("page")),
        "kind":kind,"q":q,"state":state,"query":params,"preview":preview,
        "show_form":bool(pk or request.method=="POST" or request.GET.get("new")=="1"),
        "editing":item,
    })
