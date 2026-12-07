"""Sales snapshot and period metrics, kept separate from verified receipts."""
from datetime import timedelta
from django.db.models import Count, Q, Sum, Exists, OuterRef, Subquery
from django.db.models.functions import TruncDate
from apps.core.utils.dates import to_jalali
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
    # Keep historical compatibility: the existing linked-buyer ratio is not
    # a conversion event. For the new cohort metric require a positive purchase
    # on or after lead creation and a completed 30-day observation window.
    from django.db.models import F
    # Use a separate rolling mature cohort so 7/30-day reports remain meaningful.
    mature = leads.filter(created_at__gte=start-timedelta(days=30),
        created_at__lt=now-timedelta(days=30)).annotate(deadline=F("created_at")+timedelta(days=30))
    purchase = PlatformSubscriptionOrder.objects.filter(
        salon_id=OuterRef("salon_id"),status=PlatformSubscriptionOrder.Status.VERIFIED,
        amount_toman__gt=0,verified_at__gte=OuterRef("created_at"),verified_at__lte=OuterRef("deadline"))
    mature = mature.annotate(converted=Exists(purchase))
    mature_total = mature.count()
    mature_paid = mature.filter(converted=True).count()
    ratio = lambda n,d: round(100*n/d,1) if d else None
    won, lost = stages.get("won",0), stages.get("lost",0)
    for row in team:
        row["win_rate"] = ratio(row["won"],row["won"]+row["lost"])
    source_rows = list(mature.order_by().values("source").annotate(
        total=Count("pk"),paid=Count("pk",filter=Q(converted=True))).order_by("-total","source")[:20])
    for row in source_rows:
        row["rate"] = ratio(row["paid"],row["total"])
        row["width"] = round(row["rate"] or 0)
    # First positive verified purchase after creation, within mature cohort window.
    converted = mature.filter(converted=True).annotate(first_purchase=Subquery(
        purchase.order_by("verified_at","pk").values("verified_at")[:1]))
    durations = [(b-a).total_seconds()/86400 for a,b in converted.values_list("created_at","first_purchase")]
    daily = dict(paid.annotate(day=TruncDate("verified_at")).order_by().values("day")
                 .annotate(total=Sum("amount_toman")).values_list("day","total"))
    first,last = timezone.localdate(start),timezone.localdate(now)
    points = [{"day":to_jalali(first+timedelta(days=i)),"amount":daily.get(first+timedelta(days=i),0)}
              for i in range((last-first).days+1)]
    peak = max((p["amount"] for p in points),default=0)
    ceiling = max(1,(peak+3)//4)*4
    for i,p in enumerate(points):
        p["x"] = f"{75+405*i/max(1,len(points)-1):.2f}"
        p["y"] = f"{106-92*p['amount']/ceiling:.2f}"
        p["tick"] = i in (0,len(points)//2,len(points)-1)
    line = " ".join(p["x"]+","+p["y"] for p in points)
    gross = paid.aggregate(total=Sum("amount_toman"))["total"] or 0
    positive = paid.filter(amount_toman__gt=0)
    positive_count = positive.count()
    previous = PlatformSubscriptionOrder.objects.filter(status=PlatformSubscriptionOrder.Status.VERIFIED,
        verified_at__gte=start-timedelta(days=days),verified_at__lt=start).aggregate(total=Sum("amount_toman"))["total"] or 0
    alerts = [{"label":"Overdue Follow-ups","count":active.filter(next_followup__lte=now).count(),"query":"stage=due","icon":"calendar-clock"},
              {"label":"Unscheduled Leads","count":active.filter(next_followup__isnull=True).count(),"query":"stage=unscheduled","icon":"calendar-x"},
              {"label":"Unassigned Leads","count":active.filter(owner__isnull=True).count(),"query":"responsible=unassigned","icon":"user-round"}]
    today = timezone.localdate(now)
    lead_first = today - timedelta(days=days-1)
    lead_daily = dict(leads.filter(created_at__date__gte=lead_first, created_at__lte=now)
        .order_by().annotate(day=TruncDate("created_at", tzinfo=timezone.get_current_timezone()))
        .values("day").annotate(total=Count("pk")).values_list("day", "total"))
    lead_values = [lead_daily.get(lead_first+timedelta(days=i), 0) for i in range(days)]
    lead_ceiling = max(1, (max(lead_values)+3)//4)*4
    lead_points = " ".join(f"{20+560*i/(days-1):.2f},{126-106*n/lead_ceiling:.2f}" for i,n in enumerate(lead_values))
    return {
        "today_followups": active.filter(next_followup__date=today).count(),
        "lead_points": lead_points, "lead_peak": lead_ceiling, "lead_total": sum(lead_values),
        "lead_ticks": [lead_first+timedelta(days=i) for i in (0,(days-1)//4,(days-1)//2,3*(days-1)//4,days-1)],
        "mature_total":mature_total,"mature_paid":mature_paid,"mature_conversion":ratio(mature_paid,mature_total),
        "mature_sources":source_rows,"win_rate":ratio(won,won+lost),
        "cycle_days":round(sum(durations)/len(durations),1) if durations else None,
        "average_order":round(gross/positive_count) if positive_count else None,
        "revenue_delta":round(100*(gross-previous)/previous,1) if previous else None,
        "periods":(7,30,90),"points":points,"peak":peak,"line":line,"area":"75,106 "+line+" 480,106",
        "axes":[{"y":106-23*i,"amount":ceiling*i//4} for i in range(5)],"alerts":alerts,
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
