"""Persistent operational handovers and assigned tasks; no financial mutations."""
from datetime import timedelta

from django import forms
from apps.core.widgets import JalaliDateWidget
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.dashboard.models import ReceptionDayChecklist, ReceptionHandover, ReceptionTask
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions_policy import P_APPOINTMENT_VIEW, has_permission


def eligible_members(salon):
    return SalonMembership.objects.filter(salon=salon, is_active=True, user__is_active=True,
        role__in=[SalonMembership.Role.RECEPTIONIST, SalonMembership.Role.MANAGER, SalonMembership.Role.OWNER])


def task_members(salon):
    return SalonMembership.objects.filter(salon=salon, is_active=True, user__is_active=True,
        role__in=[SalonMembership.Role.RECEPTIONIST, SalonMembership.Role.MANAGER,
                  SalonMembership.Role.OWNER, SalonMembership.Role.SUPPORT])


def member_label(member):
    return member.user.full_name or member.user.display_phone


class MemberChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return member_label(obj)


class HandoverForm(forms.Form):
    recipient = MemberChoice(queryset=SalonMembership.objects.none(), label="تحویل به")
    handover_time = forms.TimeField(label="ساعت تحویل شیفت", required=False, widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "step": 60}))
    note = forms.CharField(max_length=2000, label="شرح کارهای باقی‌مانده", widget=forms.Textarea(attrs={"rows": 3, "placeholder": "موارد مهم برای همکار شیفت بعدی"}))
    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["recipient"].empty_label = "انتخاب همکار"
        self.fields["recipient"].queryset = eligible_members(request.salon).exclude(user=request.user).select_related("user")
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"


class TaskForm(forms.Form):
    assignee = MemberChoice(queryset=SalonMembership.objects.none(), label="مسئول انجام")
    title = forms.CharField(max_length=160, label="عنوان وظیفه")
    due_on = forms.DateField(label="مهلت انجام", widget=JalaliDateWidget(attrs={"portal_target": "#ro-task"}))
    due_time = forms.TimeField(label="ساعت سررسید", required=False, widget=forms.TimeInput(format="%H:%M", attrs={"type":"time", "step":60}))
    priority = forms.TypedChoiceField(label="اولویت", choices=ReceptionTask.Priority.choices, coerce=int, initial=ReceptionTask.Priority.NORMAL, required=False, empty_value=ReceptionTask.Priority.NORMAL)
    description = forms.CharField(label="توضیحات تکمیلی", required=False, max_length=1000, widget=forms.Textarea(attrs={"rows":2, "placeholder":"جزئیات انجام وظیفه"}))
    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].widget.attrs["placeholder"] = "مثلاً پیگیری نوبت‌های فردا"
        self.fields["assignee"].queryset = task_members(request.salon).select_related("user")
        self.fields["assignee"].empty_label = "انتخاب مسئول"
        self.fields["assignee"].initial = request.membership.pk
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"

    def clean_due_on(self):
        day = self.cleaned_data["due_on"]
        today = timezone.localdate()
        if not today <= day <= today + timedelta(days=365):
            raise forms.ValidationError("مهلت باید از امروز تا یک سال آینده باشد.")
        return day


def _pk(request):
    raw = request.POST.get("item_id", "")
    return int(raw) if raw.isascii() and raw.isdigit() and 0 < len(raw) <= 18 else 0


@salon_required
@require_http_methods(["GET", "POST"])
def operations(request):
    membership = request.membership
    if (not membership or not has_permission(membership, P_APPOINTMENT_VIEW)
            or membership.role not in [SalonMembership.Role.RECEPTIONIST, SalonMembership.Role.MANAGER, SalonMembership.Role.OWNER]):
        raise PermissionDenied
    salon, user = request.salon, request.user
    today = timezone.localdate()
    handovers = ReceptionHandover.scoped(salon)
    tasks = ReceptionTask.scoped(salon)
    handover_form = HandoverForm(request=request, initial={"handover_time": timezone.localtime().time().replace(second=0, microsecond=0)})
    task_form = TaskForm(request=request, initial={"due_on": today})
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "handover":
            handover_form = HandoverForm(request.POST, request=request)
            if handover_form.is_valid():
                with transaction.atomic():
                    recipient = eligible_members(salon).select_for_update().filter(pk=handover_form.cleaned_data["recipient"].pk).exclude(user=user).first()
                    if not recipient:
                        raise PermissionDenied
                    checklist = ReceptionDayChecklist.scoped(salon).filter(user=user, day=today).first()
                    ReceptionHandover.objects.create(salon=salon, sender=user, recipient=recipient.user, day=today,
                        handover_time=handover_form.cleaned_data["handover_time"] or timezone.localtime().time().replace(second=0, microsecond=0),
                        note=handover_form.cleaned_data["note"], checklist_snapshot=checklist.checked if checklist else [])
                messages.success(request, "گزارش تحویل ثبت شد.")
                return redirect(reverse("dashboard:reception_operations") + "?tab=handover")
        elif action == "task":
            task_form = TaskForm(request.POST, request=request)
            if task_form.is_valid():
                with transaction.atomic():
                    assignee = task_members(salon).select_for_update().filter(pk=task_form.cleaned_data["assignee"].pk).first()
                    if not assignee:
                        raise PermissionDenied
                    ReceptionTask.objects.create(salon=salon, creator=user, assignee=assignee.user,
                        title=task_form.cleaned_data["title"], due_on=task_form.cleaned_data["due_on"],
                        due_time=task_form.cleaned_data["due_time"], priority=task_form.cleaned_data["priority"], description=task_form.cleaned_data["description"])
                messages.success(request, "وظیفه ثبت شد.")
                return redirect("dashboard:reception_operations")
        elif action == "receive":
            row = get_object_or_404(handovers.filter(recipient=user), pk=_pk(request))
            handovers.filter(pk=row.pk, recipient=user, received_at__isnull=True).update(received_at=timezone.now(), updated_at=timezone.now())
            if request.POST.get("origin") == "reception_workspace" and membership.role == SalonMembership.Role.RECEPTIONIST:
                return redirect("dashboard:home")
            return redirect(reverse("dashboard:reception_operations") + "?tab=handover")
        elif action == "complete":
            row = get_object_or_404(tasks.filter(assignee=user), pk=_pk(request))
            tasks.filter(pk=row.pk, assignee=user, completed_at__isnull=True).update(completed_at=timezone.now(), updated_at=timezone.now())
            if request.POST.get("origin") == "reception_workspace" and membership.role == SalonMembership.Role.RECEPTIONIST:
                return redirect("dashboard:home")
            return redirect("dashboard:reception_operations")
        else:
            messages.error(request, "عملیات معتبر نیست.")
    is_manager = membership.role in [SalonMembership.Role.OWNER, SalonMembership.Role.MANAGER]
    visible_handovers = handovers if is_manager else handovers.filter(Q(sender=user) | Q(recipient=user))
    visible_tasks = tasks if is_manager else tasks.filter(Q(creator=user) | Q(assignee=user))
    checklists = ReceptionDayChecklist.scoped(salon)
    if not is_manager:
        checklists = checklists.filter(user=user)
    stats = visible_tasks.aggregate(
        opened=Count("pk", filter=Q(completed_at__isnull=True)),
        due=Count("pk", filter=ReceptionTask.due_filter()),
        completed=Count("pk", filter=Q(completed_at__date=today)),
    )
    stats["unread"] = handovers.filter(recipient=user, received_at__isnull=True).count()
    tab = request.GET.get("tab", "tasks")
    if tab not in ("tasks", "handover", "history"):
        tab = "tasks"
    if handover_form.is_bound:
        tab = "handover"
    elif task_form.is_bound:
        tab = "tasks"
    task_status = request.GET.get("status", "all")
    if task_status == "open":
        visible_tasks = visible_tasks.filter(completed_at__isnull=True)
    elif task_status == "done":
        visible_tasks = visible_tasks.filter(completed_at__isnull=False)
    elif task_status == "due":
        visible_tasks = visible_tasks.filter(ReceptionTask.due_filter())
    else:
        task_status = "all"
    assignees = task_members(salon).select_related("user").order_by("user__full_name", "pk")
    assignee = request.GET.get("assignee", "")
    if assignee.isascii() and assignee.isdigit() and len(assignee) <= 18:
        visible_tasks = visible_tasks.filter(assignee_id=int(assignee))
    else:
        assignee = ""
    return render(request, "dashboard/reception_operations.html", {
        "stats": stats, "active_tab": tab, "task_status": task_status,
        "assignees": assignees, "assignee_filter": assignee,
        "handover_form": handover_form, "task_form": task_form,
        "handovers": Paginator(visible_handovers.select_related("sender","recipient").order_by("-created_at","-pk"), 15).get_page(request.GET.get("handover_page")),
        "tasks": Paginator(visible_tasks.select_related("creator","assignee").order_by("completed_at","-priority","due_on","due_time","pk"), 15).get_page(request.GET.get("task_page")),
        "checklists": checklists.select_related("user").order_by("-day","-pk")[:15],
        "today": today, "local_time": timezone.localtime().time(),
    })
