"""Management-only request queue across existing employee request sources."""
from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from apps.staff.models import SpecialistRequest
from apps.staff.request_forms import SpecialistReviewForm
from apps.salons.models import SalonMembership, SupportLeave
from apps.dashboard.support_employment import review_support_leave
from apps.core.widgets import JalaliDateWidget

class Filters(forms.Form):
    q = forms.CharField(required=False, max_length=160)
    role = forms.ChoiceField(required=False, choices=[("", "همه نقش‌ها"), ("specialist", "متخصص"), ("support", "نیروی خدماتی")])
    kind = forms.ChoiceField(required=False, choices=[("", "همه انواع")] + list(SpecialistRequest.Kind.choices))
    status = forms.ChoiceField(required=False, choices=[("", "همه وضعیت‌ها")] + list(SpecialistRequest.Status.choices))
    start = forms.DateField(required=False, widget=JalaliDateWidget())
    end = forms.DateField(required=False, widget=JalaliDateWidget())

def normalize(value):
    return str(value or "").translate(str.maketrans("يىك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","ییک01234567890123456789")).replace("‌","").replace("ـ","").casefold().replace(" ","")

def review_workspace(request):
    specialists = SpecialistRequest.scoped(request.salon).filter(staff__salon=request.salon)
    support = SupportLeave.objects.filter(member__salon=request.salon, member__role=SalonMembership.Role.SUPPORT)
    if request.method == "POST":
        form = SpecialistReviewForm(request.POST)
        if not form.is_valid():
            return HttpResponseBadRequest("اطلاعات بررسی معتبر نیست.")
        d = form.cleaned_data
        source = request.POST.get("source", "specialist")
        if source == "specialist":
            changed = specialists.filter(pk=d["request_id"],status="pending").update(
                status=d["decision"],review_note=d["review_note"],reviewer=request.membership,
                reviewed_at=timezone.now(),updated_at=timezone.now())
            if not changed:
                return HttpResponseBadRequest("درخواست قبلاً بررسی شده یا در دسترس نیست.")
            messages.success(request,"نتیجه بررسی ثبت شد؛ اعمال عملیاتی درخواست متخصص از بخش مربوطه انجام می‌شود.")
        elif source == "support":
            with transaction.atomic():
                leave = get_object_or_404(support,pk=d["request_id"],status="pending")
                member = get_object_or_404(SalonMembership.objects.select_for_update(),pk=leave.member_id,salon=request.salon,role=SalonMembership.Role.SUPPORT)
                if not review_support_leave(member,leave.pk,d["decision"],d["review_note"]):
                    messages.error(request,"مرخصی هم‌پوشان وجود دارد.")
                else:
                    messages.success(request,"نتیجه درخواست مرخصی ثبت شد.")
        else:
            return HttpResponseBadRequest("نوع درخواست معتبر نیست.")
        return redirect("dashboard:specialist_requests_review")
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET","POST"])
    rows = []
    for row in specialists.select_related("staff__membership__user","staff__guest"):
        rows.append(dict(source="specialist",id=row.pk,name=row.staff.full_display_name,role="specialist",role_label="متخصص",kind=row.kind,kind_label=row.get_kind_display(),status=row.status,status_label=row.get_status_display(),created=row.created_at,description=row.description,start=row.start_date,end=row.end_date,start_time=row.start_time,end_time=row.end_time,note=row.review_note))
    for row in support.select_related("member__user"):
        rows.append(dict(source="support",id=row.pk,name=row.member.user.full_name or row.member.user.display_phone,role="support",role_label="نیروی خدماتی",kind="leave",kind_label="مرخصی",status=row.status,status_label=row.get_status_display(),created=row.created_at,description=row.reason,start=row.start_date,end=row.end_date,note=row.review_note))
    counts = {s:sum(r["status"]==s for r in rows) for s in ("pending","approved","rejected")}
    counts["total"]=len(rows)
    tab = "history" if request.GET.get("tab")=="history" else "pending"
    form=Filters(request.GET)
    form.is_valid()
    d=form.cleaned_data
    q=d.get("q","")
    rows=[r for r in rows if (r["status"]=="pending") == (tab=="pending")
        and all(normalize(w) in normalize(r["name"]) for w in q.split()[:8])
        and (not d.get("role") or r["role"]==d["role"])
        and (not d.get("kind") or r["kind"]==d["kind"])
        and (not d.get("status") or r["status"]==d["status"])
        and (not d.get("start") or timezone.localtime(r["created"]).date()>=d["start"])
        and (not d.get("end") or timezone.localtime(r["created"]).date()<=d["end"])]
    rows.sort(key=lambda r:(r["created"],r["source"],r["id"]),reverse=True)
    return render(request,"dashboard/employee_requests.html",{"counts":counts,"tab":tab,"filters":form,"page":Paginator(rows,10).get_page(request.GET.get("page"))})
