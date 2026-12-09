from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Case, When, Value, IntegerField, F
from django.http import HttpResponseBadRequest, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.staff.models import SpecialistTask
from apps.staff.task_forms import SpecialistTaskForm


def render_tasks(request, profile):
    own = SpecialistTask.scoped(request.salon).filter(staff=profile)
    today = timezone.localdate()
    form = SpecialistTaskForm()
    modal = ""
    selected = None
    def owned_task(raw):
        if not raw or not raw.isascii() or not raw.isdigit() or len(raw) > 18:
            from django.http import Http404
            raise Http404
        return get_object_or_404(own, pk=int(raw))
    if request.method == "POST":
        action = request.POST.get("action")
        if action in {"create", "edit"}:
            selected = owned_task(request.POST.get("task_id", "")) if action == "edit" else None
            form = SpecialistTaskForm(request.POST, instance=selected)
            if form.is_valid():
                task = form.save(commit=False)
                task.salon = request.salon
                task.staff = profile
                task.save()
                messages.success(request, "وظیفه ذخیره شد.")
                return redirect("dashboard:specialist_section", section="tasks")
            modal = action
        elif action in {"complete", "reopen", "delete"}:
            selected = owned_task(request.POST.get("task_id", ""))
            if action == "delete":
                selected.delete()
            else:
                selected.completed = action == "complete"
                selected.save(update_fields=["completed", "updated_at"])
            return redirect("dashboard:specialist_section", section="tasks")
        else:
            return HttpResponseBadRequest()
    elif request.method == "GET":
        modal = request.GET.get("modal", "")
        if modal in {"edit", "delete", "detail"}:
            selected = owned_task(request.GET.get("task", ""))
            if modal == "edit":
                form = SpecialistTaskForm(instance=selected)
        elif modal != "create":
            modal = ""
    else:
        return HttpResponseNotAllowed(["GET", "POST"])
    stats = own.aggregate(total=Count("pk"), today=Count("pk", filter=Q(completed=False, due_date=today)),
        completed_count=Count("pk", filter=Q(completed=True)), overdue=Count("pk", filter=Q(completed=False, due_date__lt=today)))
    stats["completed"] = stats.pop("completed_count")
    status = request.GET.get("status", "all")
    filters = {"all": Q(), "today": Q(completed=False, due_date=today), "upcoming": Q(completed=False, due_date__gt=today),
        "overdue": Q(completed=False, due_date__lt=today), "completed": Q(completed=True)}
    if status not in filters:
        status = "all"
    query = request.GET.get("q", "").strip()[:160]
    rows = own.filter(filters[status])
    if query:
        rows = rows.filter(Q(title__icontains=query) | Q(description__icontains=query))
    sort = request.GET.get("sort", "due")
    if sort == "priority":
        rows = rows.annotate(priority_rank=Case(When(priority="high", then=Value(0)), When(priority="normal", then=Value(1)), default=Value(2), output_field=IntegerField())).order_by("completed", "priority_rank", F("due_date").asc(nulls_last=True), "-pk")
    elif sort == "new":
        rows = rows.order_by("-created_at", "-pk")
    else:
        sort = "due"
        rows = rows.order_by("completed", F("due_date").asc(nulls_last=True), "-pk")
    params = request.GET.copy()
    for key in ("modal", "task", "page"):
        params.pop(key, None)
    return render(request, "dashboard/specialist_tasks.html", {"profile": profile, "form": form, "modal": modal,
        "selected": selected, "stats": stats, "today": today, "status": status, "q": query, "sort": sort,
        "filters_query": params.urlencode(), "page": Paginator(rows, 15).get_page(request.GET.get("page"))})
