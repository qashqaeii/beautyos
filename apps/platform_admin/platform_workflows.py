"""Operator-controlled internal automation; no external messaging or billing."""
from datetime import timedelta
from django import forms
from django.db import transaction
from django.db.models import Count
from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponseBadRequest
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformWorkflow, PlatformWorkflowExecution, CustomerSuccessTask
from apps.platform_admin.audience_segments import audience_queryset, segment_rules
from apps.salons.models import Salon

TRIGGERS = {"onboarding": "setup", "renewal": "renewal", "recovery": "declining"}


def candidates(workflow, now):
    return audience_queryset(now).filter(segment_rules(now)[TRIGGERS[workflow.trigger]])


def run_workflow(pk, *, apply=False, actor=None, limit=100):
    now = timezone.now()
    limit = max(1, min(int(limit), 100))
    period = timezone.localdate(now).strftime("%Y-%m")
    with transaction.atomic():
        workflow = PlatformWorkflow.objects.select_for_update().get(pk=pk)
        qs = candidates(workflow, now)
        qs = qs.exclude(pk__in=PlatformWorkflowExecution.objects.filter(workflow=workflow, period_key=period).values("salon_id"))
        qs = qs.exclude(pk__in=CustomerSuccessTask.objects.filter(kind=workflow.trigger, completed_at__isnull=True).values("salon_id"))
        count = qs.count()
        result = {"eligible": count, "created": 0, "preview": not apply}
        if not apply or not workflow.is_active:
            return result
        ids = list(qs.order_by("pk").values_list("pk", flat=True)[:limit])
        for salon_id in ids:
            Salon.objects.select_for_update().get(pk=salon_id)
            if not candidates(workflow, now).filter(pk=salon_id).exists():
                continue
            if CustomerSuccessTask.objects.filter(salon_id=salon_id, kind=workflow.trigger, completed_at__isnull=True).exists():
                continue
            task = CustomerSuccessTask.objects.create(salon_id=salon_id, kind=workflow.trigger,
                note=workflow.note, due_at=now+timedelta(days=1), created_by=actor)
            PlatformWorkflowExecution.objects.create(workflow=workflow, salon_id=salon_id, period_key=period, task=task)
            result["created"] += 1
        return result


class WorkflowForm(forms.ModelForm):
    class Meta:
        model = PlatformWorkflow
        fields = ("name", "trigger", "note")
        labels = {"name": "عنوان گردش‌کار", "trigger": "محرک", "note": "شرح اقدام داخلی"}


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    form = WorkflowForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:platform_workflows")
    return render(request, "platform_admin/platform_workflows.html", {
        "form": form, "page": Paginator(PlatformWorkflow.objects.annotate(total=Count("executions")),25).get_page(request.GET.get("page")),
        "history": PlatformWorkflowExecution.objects.select_related("workflow","salon","task")[:30],
    })


@platform_required
@require_POST
@transaction.atomic
def toggle(request, pk):
    obj = get_object_or_404(PlatformWorkflow.objects.select_for_update(), pk=pk)
    active = request.POST.get("active")
    if active not in ("0","1"):
        return HttpResponseBadRequest("وضعیت نامعتبر است.")
    obj.is_active = active == "1"
    obj.save(update_fields=["is_active","updated_at"])
    return redirect("platform_admin:platform_workflows")


@platform_required
@require_POST
def run_view(request, pk):
    obj = get_object_or_404(PlatformWorkflow, pk=pk)
    action = request.POST.get("action")
    if action not in ("preview","apply") or (action == "apply" and not obj.is_active):
        return HttpResponseBadRequest("عملیات نامعتبر است.")
    result = run_workflow(pk, apply=action=="apply", actor=request.user)
    return render(request,"platform_admin/platform_workflow_result.html",{"workflow":obj,"result":result})
