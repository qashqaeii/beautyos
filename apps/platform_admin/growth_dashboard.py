"""Observed acquisition performance; source labels are not verified attribution."""
from datetime import timedelta
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalesLead, PlatformSubscriptionOrder
from apps.platform_admin.unit_economics import unit_economics


def growth_metrics(*, days=30, now=None):
    now = now or timezone.now()
    start = timezone.localdate(now) - timedelta(days=days-1)
    cohort = SalesLead.objects.filter(created_at__date__gte=start, created_at__lte=now)
    paid = PlatformSubscriptionOrder.objects.filter(
        salon_id=OuterRef("salon_id"), status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now,
        verified_at__gte=OuterRef("created_at"),
    )
    cohort = cohort.annotate(observed_purchase=Exists(paid))
    totals = cohort.aggregate(total=Count("pk"), linked=Count("pk", filter=Q(salon_id__isnull=False)),
                              purchased=Count("pk", filter=Q(observed_purchase=True)))
    sources = list(cohort.order_by().values("source").annotate(
        total=Count("pk"), linked=Count("pk", filter=Q(salon_id__isnull=False)),
        purchased=Count("pk", filter=Q(observed_purchase=True)),
    ).order_by("-total", "source")[:30])
    for row in sources:
        row["ratio"] = round(100*row["purchased"]/row["total"], 1)
    stages = dict(cohort.order_by().values("stage").annotate(n=Count("pk")).values_list("stage", "n"))
    return {"days": days, "totals": totals, "sources": sources,
            "stages": [{"label": label, "count": stages.get(key, 0)} for key,label in SalesLead._meta.get_field("stage").choices],
            "ratio": round(100*totals["purchased"]/totals["total"], 1) if totals["total"] else None,
            "economics": unit_economics(days=days, now=now)}


@platform_required
@require_GET
def dashboard(request):
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in {"7", "30", "90"} else 30
    return render(request, "platform_admin/growth_dashboard.html", growth_metrics(days=days))
