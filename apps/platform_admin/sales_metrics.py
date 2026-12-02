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
    return {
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
