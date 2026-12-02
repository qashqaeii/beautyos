"""Sales snapshot and period metrics, kept separate from verified receipts."""
from datetime import timedelta
from django.db.models import Count, Q, Sum
from django.utils import timezone
from apps.platform_admin.models import SalesLead, PlatformSubscriptionOrder, SalesActivity


def sales_metrics(*, days=30, now=None):
    now = now or timezone.now()
    start = now - timedelta(days=days)
    leads = SalesLead.objects.all()
    active = leads.exclude(stage__in=["won", "lost"])
    cohort = leads.filter(created_at__gte=start, created_at__lte=now)
    paid = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED,
        verified_at__gte=start, verified_at__lte=now,
    )
    paid_salons = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now,
    ).values("salon_id")
    cohort_total = cohort.count()
    cohort_paid = cohort.filter(salon_id__in=paid_salons).count()
    stages = dict(leads.order_by().values_list("stage").annotate(total=Count("pk")))
    total = sum(stages.values())
    # Workload is attributed to the current assignee; activity to its actual author.
    # Neither is a historical commission or revenue attribution.
    workload = leads.order_by().values("owner_id").annotate(
        assigned=Count("pk"),
        active=Count("pk", filter=~Q(stage__in=["won", "lost"])),
        due=Count("pk", filter=~Q(stage__in=["won", "lost"]) & Q(next_followup__lte=now)),
        won=Count("pk", filter=Q(stage="won")),
        lost=Count("pk", filter=Q(stage="lost")),
    )
    activity = SalesActivity.objects.filter(created_at__gte=start, created_at__lte=now,
        author__isnull=False).order_by().values("author_id").annotate(
        calls=Count("pk", filter=Q(kind="call")),
        meetings=Count("pk", filter=Q(kind="meeting")),
        notes=Count("pk", filter=Q(kind="note")),
    )
    from django.contrib.auth import get_user_model
    workload = {row["owner_id"]: row for row in workload}
    activity = {row["author_id"]: row for row in activity}
    operators = get_user_model().objects.filter(
        Q(is_active=True, is_superuser=True) | Q(pk__in=set(workload) - {None}) | Q(pk__in=activity),
    ).order_by("full_name", "pk")
    team = []
    for operator in operators:
        team.append({
            "name": str(operator), "id": operator.pk,
            "available": operator.is_active and operator.is_superuser,
            **{key: workload.get(operator.pk, {}).get(key, 0) for key in ("assigned", "active", "due", "won", "lost")},
            **{key: activity.get(operator.pk, {}).get(key, 0) for key in ("calls", "meetings", "notes")},
        })
    return {
        "team": team, "unassigned": workload.get(None, {}).get("assigned", 0),
        "unassigned_active": workload.get(None, {}).get("active", 0),
        "days": days, "total": total, "cohort_total": cohort_total,
        "cohort_paid": cohort_paid,
        "conversion": round(100 * cohort_paid / cohort_total, 1) if cohort_total else None,
        "active_count": active.count(),
        "overdue": active.filter(next_followup__lt=now).count(),
        "unscheduled": active.filter(next_followup__isnull=True).count(),
        "paid_orders": paid.count(),
        "paid_salons": paid.values("salon_id").distinct().count(),
        "receipts": paid.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "activities": SalesActivity.objects.filter(created_at__gte=start, created_at__lte=now).count(),
        "stages": [{"key": key, "label": label, "count": stages.get(key, 0),
                    "percent": round(100 * stages.get(key, 0) / total) if total else 0}
                   for key, label in SalesLead._meta.get_field("stage").choices],
        "sources": list(cohort.order_by().values("source").annotate(
            total=Count("pk"), paid=Count("pk", filter=Q(salon_id__in=paid_salons)),
        ).order_by("-total", "source")[:20]),
        "loss_reasons": list(leads.filter(stage="lost").exclude(loss_reason="").order_by()
                            .values("loss_reason").annotate(total=Count("pk")).order_by("-total", "loss_reason")[:20]),
    }
