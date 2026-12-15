"""Restricted workspace for support employees; no customer or finance queries."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import redirect, render, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.dashboard.models import ReceptionTask
from apps.salons.models import SalonMembership

@require_http_methods(["GET", "POST"])
def support_workspace(request):
    if request.membership.role != SalonMembership.Role.SUPPORT:
        raise PermissionDenied
    tasks = ReceptionTask.scoped(request.salon).filter(assignee=request.user)
    from apps.dashboard.support_employment import context_for, employee_leave
    from apps.salons.models import SupportLeave
    if request.method == "POST":
        if request.POST.get("action") == "leave":
            employee_leave(request)
            return redirect("dashboard:home")
        if request.POST.get("action") == "withdraw":
            raw=request.POST.get("item","")
            if not raw.isascii() or not raw.isdigit() or len(raw)>18:
                raise PermissionDenied
            from django.db import transaction
            with transaction.atomic():
                SalonMembership.objects.select_for_update().get(pk=request.membership.pk)
                SupportLeave.objects.filter(member=request.membership,pk=int(raw),status="pending").update(status="withdrawn",updated_at=timezone.now())
            return redirect("dashboard:home")
        raw = request.POST.get("task", "")
        if request.POST.get("action") != "complete" or not raw.isascii() or not raw.isdigit() or len(raw) > 18:
            raise PermissionDenied
        task = get_object_or_404(tasks, pk=int(raw))
        tasks.filter(pk=task.pk, completed_at__isnull=True).update(
            completed_at=timezone.now(), updated_at=timezone.now())
        messages.success(request, "انجام وظیفه ثبت شد.")
        return redirect("dashboard:home")
    today = timezone.localdate()
    return render(request, "dashboard/support_workspace.html", {
        "tasks": Paginator(tasks.order_by("completed_at", "due_on", "-priority", "pk"), 10).get_page(request.GET.get("page")),
        "open_count": tasks.filter(completed_at__isnull=True).count(),
        "today_count": tasks.filter(due_on=today, completed_at__isnull=True).count(),
        "done_count": tasks.filter(completed_at__date=today).count(),
        "today": today,
        **context_for(request.membership),
    })
