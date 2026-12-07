"""Read-only operational overview of internal automation and message preparation."""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.platform_admin.models import (
    PlatformWorkflow, PlatformWorkflowExecution, PlatformMessage,
    PlatformContactPreference,
)


def workspace_context(days=30, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    first = today - timedelta(days=days-1)
    workflows = PlatformWorkflow.objects.all()
    messages = PlatformMessage.objects.all()
    queue = messages.aggregate(
        queued=Count("pk", filter=Q(status="queued")),
        due=Count("pk", filter=Q(status="queued", scheduled_at__lte=now)),
        blocked=Count("pk", filter=Q(status="blocked")),
        canceled=Count("pk", filter=Q(status="canceled")),
    )
    executions = PlatformWorkflowExecution.objects.all()
    recent = executions.filter(created_at__date__gte=first, created_at__lte=now)
    planned = messages.filter(created_at__date__gte=first, created_at__lte=now)
    def daily(qs):
        return {row["day"]: row["total"] for row in qs.order_by().annotate(
            day=TruncDate("created_at", tzinfo=timezone.get_current_timezone())
        ).values("day").annotate(total=Count("pk"))}
    task_days = daily(recent)
    message_days = daily(planned)
    dates = [first + timedelta(days=i) for i in range(days)]
    task_counts = [task_days.get(day, 0) for day in dates]
    message_counts = [message_days.get(day, 0) for day in dates]
    maximum = max([1] + task_counts + message_counts)
    def points(counts):
        return " ".join(f"{20+i*560/(days-1):.2f},{126-n*106/maximum:.2f}"
                        for i, n in enumerate(counts))
    channels = []
    for key, label, icon in (("sms", "پیامک", "message-square"), ("email", "ایمیل", "mail")):
        channels.append({
            "key": key, "label": label, "icon": icon,
            "queued": messages.filter(template__channel=key, status="queued").count(),
            "consents": PlatformContactPreference.objects.filter(channel=key, opted_in=True, user__is_active=True).count(),
        })
    return {
        "days": days, "active": workflows.filter(is_active=True).count(),
        "workflow_count": workflows.count(), "queue": queue, "channels": channels,
        "created_tasks": recent.count(), "prepared_messages": planned.count(),
        "overdue_tasks": executions.filter(task__completed_at__isnull=True, task__due_at__lte=now).count(),
        "task_points": points(task_counts), "message_points": points(message_counts),
        "chart_max": maximum, "chart_has_activity": any(task_counts) or any(message_counts),
        "chart_ticks": [dates[i] for i in (0,(days-1)//4,(days-1)//2,3*(days-1)//4,days-1)],
    }
