"""Ordered conversion milestones for attributed registrations; no invented traffic denominator."""
from datetime import timedelta
from django.db.models import Count, Q, OuterRef, Subquery, Exists, F
from django.shortcuts import render
from django.core.paginator import Paginator
from django.db.models.functions import TruncWeek
from urllib.parse import urlencode
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import (
    RegistrationAttribution, MarketingCampaign, PlatformActivityEvent, PlatformSubscriptionOrder,
)

ACTIVATION_EVENTS = (PlatformActivityEvent.Kind.APPOINTMENT_COMPLETED, PlatformActivityEvent.Kind.INVOICE_CREATED)


def funnel_metrics(*, days=30, horizon=30, campaign_id=None, source=None, now=None, detail=None, detail_page=1, sort='volume', comparison_page=1):
    now = now or timezone.now()
    start = timezone.localdate(now) - timedelta(days=days-1)
    cohort = RegistrationAttribution.objects.filter(created_at__date__gte=start, created_at__lte=now)
    if campaign_id is not None:
        cohort = cohort.filter(campaign_id=campaign_id)
    if source:
        cohort = cohort.filter(source=source)
    # Equal observation window for completed cohorts, preventing recent registrations
    # from being reported as failures before they have had time to convert.
    mature = cohort.filter(created_at__lte=now-timedelta(days=horizon))
    mature = mature.annotate(deadline=F("created_at")+timedelta(days=horizon))
    activity = PlatformActivityEvent.objects.filter(
        Q(occurred_at__gte=OuterRef("salon__settings__onboarding_completed_at")),
        salon_id=OuterRef("salon_id"), kind__in=ACTIVATION_EVENTS,
        occurred_at__gte=OuterRef("created_at"), occurred_at__lte=OuterRef("deadline"),
    ).order_by("occurred_at", "pk")
    mature = mature.annotate(activation_at=Subquery(activity.values("occurred_at")[:1]))
    purchase = PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("salon_id"),
        status="verified", verified_at__gte=OuterRef("activation_at"),
        verified_at__lte=OuterRef("deadline"))
    any_purchase = PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("salon_id"),
        status="verified", verified_at__gte=OuterRef("created_at"), verified_at__lte=OuterRef("deadline"))
    mature = mature.annotate(paid_after_activation=Exists(purchase), has_any_purchase=Exists(any_purchase))
    setup = Q(salon__settings__onboarding_completed_at__gte=F("created_at"),
              salon__settings__onboarding_completed_at__lte=F("deadline"))
    active = setup & Q(activation_at__isnull=False)
    paid = active & Q(paid_after_activation=True)
    totals = mature.aggregate(registered=Count("pk"), setup=Count("pk",filter=setup),
        activated=Count("pk",filter=active), purchased=Count("pk",filter=paid),
        any_paid=Count("pk",filter=Q(has_any_purchase=True)))
    def rate(n,d):
        return round(100*n/d,1) if d else None
    stages = []
    previous = totals["registered"]
    for key,label in (("registered","ثبت‌نام منتسب"),("setup","تکمیل راه‌اندازی"),
                      ("activated","اولین تکمیل نوبت یا صدور فاکتور"),("purchased","خرید تأییدشده پس از فعال‌سازی")):
        count=totals[key]
        stages.append({"key":key,"label":label,"count":count,"rate":rate(count,previous),
                       "overall":rate(count,totals["registered"]),"gap":previous-count})
        previous=count
    grouped=mature.order_by().values("campaign_id","campaign__name","campaign_code","source").annotate(
        registered=Count("pk"), setup=Count("pk",filter=setup),
        activated=Count("pk",filter=active), purchased=Count("pk",filter=paid),
        any_paid=Count("pk",filter=Q(has_any_purchase=True))).order_by("-registered","campaign_id","source","campaign_code")
    rows=list(grouped)
    for row in rows:
        row["rate"]=rate(row["purchased"],row["registered"])
    for row in rows:
        row["setup_rate"]=rate(row["setup"],row["registered"])
        row["activation_rate"]=rate(row["activated"],row["setup"])
    if sort == "conversion":
        rows.sort(key=lambda row: (-(row["rate"] or 0), -row["registered"]))
    comparison=Paginator(rows,15).get_page(comparison_page)
    for stage in stages:
        stage["loss"]=round(100-stage["rate"],1) if stage["rate"] is not None else None
    candidates=[s for s in stages[1:] if s["loss"] is not None]
    bottleneck=max(candidates,key=lambda s:s["loss"],default=None)
    if bottleneck and not bottleneck["gap"]:
        bottleneck=None
    weekly=list(mature.order_by().annotate(week=TruncWeek("created_at")).values("week").annotate(
        registered=Count("pk"),setup=Count("pk",filter=setup),activated=Count("pk",filter=active),
        purchased=Count("pk",filter=paid)).order_by("week"))
    trend=[{"date":r["week"].date().isoformat(),"n":r["registered"],
        "setup":rate(r["setup"],r["registered"]),"activation":rate(r["activated"],r["registered"]),
        "paid":rate(r["purchased"],r["registered"])} for r in weekly]
    gaps={"setup":~setup,"activated":setup & ~active,"purchased":active & ~paid}
    details=None
    if detail in gaps:
        # Explicit null check ensures incomplete onboarding is included.
        condition=gaps[detail]
        if detail=="setup":
            condition=Q(salon__settings__onboarding_completed_at__isnull=True)|~setup
        details=Paginator(mature.filter(condition).select_related("salon","salon__settings").order_by("-created_at","-pk"),20).get_page(detail_page)
    return {"comparison":comparison,"trend":trend,"bottleneck":bottleneck,"details":details,
            "days":days,"horizon":horizon,"cohort_total":cohort.count(),
            "pending":cohort.count()-totals["registered"],"totals":totals,"stages":stages,
            "rows":comparison,"conversion":rate(totals["purchased"],totals["registered"]),
            "purchase_rate":rate(totals["any_paid"],totals["registered"]),
            "outside_path":totals["any_paid"]-totals["purchased"]}


@platform_required
@require_GET
def dashboard(request):
    raw=request.GET.get("days","90")
    days=int(raw) if raw in {"30","90","180"} else 90
    raw=request.GET.get("horizon","30")
    horizon=int(raw) if raw in {"7","14","30"} else 30
    campaign=None
    raw=request.GET.get("campaign","")
    if raw.isascii() and raw.isdigit() and len(raw)<=18:
        campaign=MarketingCampaign.objects.filter(pk=int(raw)).first()
    sources=list(RegistrationAttribution.objects.order_by("source").values_list("source",flat=True).distinct())
    source=request.GET.get("source","")
    source=source if source in sources else ""
    detail=request.GET.get("detail","")
    detail=detail if detail in ("setup","activated","purchased") else ""
    sort="conversion" if request.GET.get("sort")=="conversion" else "volume"
    query=urlencode(dict(days=days,horizon=horizon,campaign=campaign.pk if campaign else "",source=source,sort=sort))
    return render(request,"platform_admin/conversion_funnel.html",{
        **funnel_metrics(days=days,horizon=horizon,campaign_id=campaign.pk if campaign else None,source=source,detail=detail,detail_page=request.GET.get("detail_page"),sort=sort,comparison_page=request.GET.get("page")),
        "source":source,"sources":sources,"detail":detail,"sort":sort,"query":query,
        "campaign":campaign,"campaigns":MarketingCampaign.objects.order_by("name","pk"),
    })
