"""Auditable operator records; no arbitrary commands, credential changes or restore actions."""
from urllib.parse import urlencode
from django import forms
from django.db.models import Count, Q
from django.urls import reverse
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
        self.fields["evidence"].widget.attrs["rows"] = 4


def registry_filters(request):
    kinds = list(OperationsRecord._meta.get_field("kind").choices)
    kind = request.GET.get("kind", "")
    status = request.GET.get("status", "")
    severity = request.GET.get("severity", "")
    return {"kind": kind if kind in dict(kinds) else "",
            "status": status if status in ("open", "closed") else "",
            "severity": severity if severity in ("normal", "high", "critical") else "",
            "q": request.GET.get("q", "").strip()[:120]}


def registry_url(filters):
    return reverse("platform_admin:operations_registry") + "?" + urlencode(filters)


class ResolutionForm(forms.Form):
    resolution = forms.CharField(max_length=2000, label="نتیجه مستند بررسی",
                                 widget=forms.Textarea(attrs={"class":"input-field","rows":4}))


def registry_response(request, form=None, selected=None, modal=None, resolution_form=None):
    filters = registry_filters(request)
    kinds = list(OperationsRecord._meta.get_field("kind").choices)
    kind = filters["kind"]
    qs = OperationsRecord.objects.select_related("created_by", "closed_by")
    if kind:
        qs = qs.filter(kind=kind)
    summary = qs.aggregate(total=Count("pk"), open=Count("pk", filter=Q(status="open")),
        closed=Count("pk", filter=Q(status="closed")),
        urgent=Count("pk", filter=Q(status="open", severity__in=["high","critical"])))
    if filters["status"]:
        qs = qs.filter(status=filters["status"])
    if filters["severity"]:
        qs = qs.filter(severity=filters["severity"])
    if filters["q"]:
        qs = qs.filter(Q(title__icontains=filters["q"]) | Q(evidence__icontains=filters["q"]) | Q(resolution__icontains=filters["q"]))
    page = Paginator(qs.order_by("-created_at","-pk"),25).get_page(request.GET.get("page"))
    return_url = registry_url(filters)
    if page.number > 1:
        return_url += "&page=" + str(page.number)
    if modal is None:
        modal = request.GET.get("modal", "")
        if modal in ("detail", "close"):
            raw = request.GET.get("item", "")
            if not (raw.isascii() and raw.isdigit() and len(raw)<19):
                return HttpResponseBadRequest("شناسه نامعتبر است.")
            selected = get_object_or_404(OperationsRecord.objects.select_related("created_by","closed_by"),pk=int(raw))
            if modal == "close" and selected.status == "closed":
                modal = "detail"
        elif modal != "new":
            modal = ""
    return render(request,"platform_admin/operations_registry.html", {
        **filters, "form": form if form is not None else RecordForm(initial={"kind":kind}),
        "resolution_form": resolution_form if resolution_form is not None else ResolutionForm(),
        "summary":summary,"page":page,"modal":modal,"selected":selected,
        "return_url":return_url,"query":urlencode(filters),
        "kind_label":dict(kinds).get(kind,"همه پرونده‌ها"),
        "tabs":[(key,label,registry_url({**filters,"kind":key})) for key,label in [("","همه")]+kinds],
        "severities":OperationsRecord._meta.get_field("severity").choices,
    })


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def desk(request):
    if request.method == "POST":
        form = RecordForm(request.POST)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.created_by = request.user
            obj.save()
            AuditLog.objects.create(actor=request.user,action="create",entity_type="operations_record",entity_id=str(obj.pk),message="پرونده عملیاتی ثبت شد")
            return redirect(registry_url(registry_filters(request)))
        return registry_response(request,form=form,modal="new")
    return registry_response(request)


@platform_required
@require_POST
@transaction.atomic
def close(request,pk):
    row=get_object_or_404(OperationsRecord.objects.select_for_update(),pk=pk)
    if row.status=="closed":
        return redirect(registry_url(registry_filters(request)))
    form = ResolutionForm(request.POST)
    if not form.is_valid():
        return registry_response(request,selected=row,modal="close",resolution_form=form)
    row.status="closed"
    row.resolution=form.cleaned_data["resolution"]
    row.closed_at=timezone.now()
    row.closed_by=request.user
    row.save(update_fields=["status","resolution","closed_at","closed_by","updated_at"])
    AuditLog.objects.create(actor=request.user,action="update",entity_type="operations_record",entity_id=str(row.pk),message="پرونده عملیاتی بسته شد")
    return redirect(registry_url(registry_filters(request)))


@platform_required
@require_GET
def access(request):
    users=get_user_model().objects
    return render(request,"platform_admin/operations_access.html",{
        "superusers":users.filter(is_superuser=True,is_active=True).count(),
        "staff_only":users.filter(is_staff=True,is_superuser=False,is_active=True).count(),
        "inactive_admin":users.filter(is_superuser=True,is_active=False).count()})
