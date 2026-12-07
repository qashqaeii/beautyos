"""Operator-controlled internal automation; no external messaging or billing."""
from datetime import timedelta
from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef
from apps.platform_admin.models import PlatformSubscriptionOrder
from django.db import transaction
from django.db.models import Count
from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.http import HttpResponseBadRequest
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformWorkflow, PlatformWorkflowExecution, CustomerSuccessTask
from apps.platform_admin.audience_segments import audience_queryset, segment_rules
from apps.salons.models import Salon

TRIGGERS = {"onboarding": "setup", "renewal": "renewal", "recovery": "declining"}


def candidates(workflow, now):
    qs = audience_queryset(now).filter(segment_rules(now)[TRIGGERS[workflow.trigger]])
    if workflow.audience != "all":
        paid = PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("pk"), status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now)
        qs = qs.annotate(workflow_has_purchase=Exists(paid)).filter(workflow_has_purchase=workflow.audience == "paid")
    return qs


def run_workflow(pk, *, apply=False, actor=None, limit=100):
    now = timezone.now()
    limit = max(1, min(int(limit), 100))
    period = timezone.localdate(now).strftime("%Y-%m")
    with transaction.atomic():
        workflow = PlatformWorkflow.objects.select_for_update().get(pk=pk)
        limit = min(limit, workflow.batch_limit)
        qs = candidates(workflow, now)
        qs = qs.exclude(pk__in=PlatformWorkflowExecution.objects.filter(workflow=workflow, period_key=period).values("salon_id"))
        qs = qs.exclude(pk__in=PlatformWorkflowExecution.objects.filter(workflow=workflow, created_at__gt=now-timedelta(days=workflow.cooldown_days)).values("salon_id"))
        qs = qs.exclude(pk__in=CustomerSuccessTask.objects.filter(kind=workflow.trigger, completed_at__isnull=True).values("salon_id"))
        count = qs.count()
        result = {"eligible": count, "created": 0, "preview": not apply, "limit": limit, "inactive": not workflow.is_active}
        if not apply or not workflow.is_active:
            return result
        owner = get_user_model().objects.filter(pk=workflow.owner_id, is_active=True, is_superuser=True).first()
        ids = list(qs.order_by("pk").values_list("pk", flat=True)[:limit])
        for salon_id in ids:
            Salon.objects.select_for_update().get(pk=salon_id)
            if not candidates(workflow, now).filter(pk=salon_id).exists():
                continue
            if CustomerSuccessTask.objects.filter(salon_id=salon_id, kind=workflow.trigger, completed_at__isnull=True).exists():
                continue
            task = CustomerSuccessTask.objects.create(salon_id=salon_id, kind=workflow.trigger,
                note=workflow.note, due_at=now+timedelta(days=workflow.due_days), created_by=actor, owner=owner)
            PlatformWorkflowExecution.objects.create(workflow=workflow, salon_id=salon_id, period_key=period, task=task)
            result["created"] += 1
        return result


class WorkflowForm(forms.ModelForm):
    class Meta:
        model = PlatformWorkflow
        fields = ("name", "trigger", "audience", "note", "due_days", "cooldown_days", "batch_limit", "owner")
        labels = {"name": "عنوان گردش‌کار", "trigger": "محرک", "note": "شرح اقدام داخلی", "audience": "شرط خرید", "due_days": "مهلت پیگیری (روز)", "cooldown_days": "حداقل فاصله تکرار (روز)", "batch_limit": "سقف هر اجرا", "owner": "مسئول پیگیری"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["owner"].queryset = get_user_model().objects.filter(is_active=True, is_superuser=True)
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"
        self.fields["owner"].empty_label = "بدون مسئول"
        for key, minimum, maximum in (("due_days", 0, 30), ("cooldown_days", 1, 365), ("batch_limit", 1, 100)):
            self.fields[key].min_value = minimum
            self.fields[key].max_value = maximum
            self.fields[key].widget.attrs.update({"min": minimum, "max": maximum})


@platform_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit(request, pk):
    workflow = get_object_or_404(PlatformWorkflow.objects.select_for_update(), pk=pk)
    if workflow.is_active:
        return HttpResponseBadRequest("پیش از ویرایش گردش‌کار را متوقف کنید.")
    form = WorkflowForm(request.POST if request.method == "POST" else None, instance=workflow)
    if workflow.executions.exists():
        form.fields["trigger"].disabled = True
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:platform_workflows")
    return render(request, "platform_admin/platform_workflows.html", workflow_context(request, form, workflow))


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    form = WorkflowForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:platform_workflows")
    return render(request, "platform_admin/platform_workflows.html", workflow_context(request, form))


def workflow_context(request, form, workflow=None):
    page = Paginator(PlatformWorkflow.objects.annotate(total=Count("executions")), 25).get_page(request.GET.get("page"))
    return_url = reverse("platform_admin:platform_workflows")
    if page.number > 1:
        return_url += "?page=" + str(page.number)
    return {
        "form": form, "workflow": workflow, "page": page,
        "history": PlatformWorkflowExecution.objects.select_related("workflow", "salon", "task")[:30],
        "show_form": bool(workflow or request.method == "POST" or request.GET.get("new") == "1"),
        "return_url": return_url,
        "new_url": return_url + ("&" if "?" in return_url else "?") + "new=1",
    }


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
