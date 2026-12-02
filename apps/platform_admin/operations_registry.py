"""Auditable operator records; no arbitrary commands, credential changes or restore actions."""
from django import forms
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import render,redirect,get_object_or_404
from django.http import HttpResponseBadRequest
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import OperationsRecord
from apps.audit.models import AuditLog


class RecordForm(forms.ModelForm):
    class Meta:
        model=OperationsRecord
        fields=("kind","title","severity","evidence")
        labels={"kind":"نوع","title":"عنوان","severity":"اهمیت","evidence":"شواهد غیرمحرمانه"}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"]="input-field"


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def desk(request):
    kind=request.GET.get("kind","")
    if kind not in dict(OperationsRecord._meta.get_field("kind").choices):
        kind=""
    form=RecordForm(request.POST if request.method=="POST" else None,initial={"kind":kind})
    if request.method=="POST" and form.is_valid():
        obj=form.save(commit=False)
        obj.created_by=request.user
        obj.save()
        AuditLog.objects.create(actor=request.user,action="create",entity_type="operations_record",entity_id=str(obj.pk),message="پرونده عملیاتی ثبت شد")
        return redirect("platform_admin:operations_registry")
    qs=OperationsRecord.objects.all()
    if kind:
        qs=qs.filter(kind=kind)
    if request.GET.get("status")=="open":
        qs=qs.filter(status="open")
    return render(request,"platform_admin/operations_registry.html",{"form":form,"kind":kind,"kinds":OperationsRecord._meta.get_field("kind").choices,
        "page":Paginator(qs,25).get_page(request.GET.get("page")),"open_count":qs.filter(status="open").count()})


@platform_required
@require_POST
@transaction.atomic
def close(request,pk):
    row=get_object_or_404(OperationsRecord.objects.select_for_update(),pk=pk)
    if row.status=="closed":
        return redirect("platform_admin:operations_registry")
    resolution=request.POST.get("resolution","").strip()
    if not resolution or len(resolution)>2000:
        return HttpResponseBadRequest("نتیجه مستند الزامی است.")
    row.status="closed"
    row.resolution=resolution
    row.closed_at=timezone.now()
    row.closed_by=request.user
    row.save(update_fields=["status","resolution","closed_at","closed_by","updated_at"])
    AuditLog.objects.create(actor=request.user,action="update",entity_type="operations_record",entity_id=str(row.pk),message="پرونده عملیاتی بسته شد")
    return redirect("platform_admin:operations_registry")


@platform_required
@require_GET
def access(request):
    users=get_user_model().objects
    return render(request,"platform_admin/operations_access.html",{
        "superusers":users.filter(is_superuser=True,is_active=True).count(),
        "staff_only":users.filter(is_staff=True,is_superuser=False,is_active=True).count(),
        "inactive_admin":users.filter(is_superuser=True,is_active=False).count()})
