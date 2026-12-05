"""First eligible campaign touch in the existing session, no third-party trackers."""
from datetime import datetime, timedelta
import re
from django.db.models import Count, Exists, OuterRef, Q, Subquery
from django.core.paginator import Paginator
from urllib.parse import urlencode
from django.shortcuts import render, get_object_or_404
from django.utils import timezone
from django.urls import resolve, Resolver404
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import MarketingCampaign, RegistrationAttribution, PlatformSubscriptionOrder

SESSION_KEY = "beautyos_first_campaign"
WINDOW = timedelta(days=30)
CODE = re.compile(r"^[a-zA-Z0-9_-]{1,80}$")
MEDIUM = re.compile(r"^[a-zA-Z0-9_-]{1,100}$")


def valid_touch(data, now):
    if not isinstance(data, dict):
        return None
    try:
        ts = datetime.fromisoformat(data["at"])
        if timezone.is_naive(ts) or not now-WINDOW <= ts <= now:
            return None
        if not CODE.fullmatch(data["source"]) or not CODE.fullmatch(data["code"]):
            return None
        return ts
    except (KeyError, ValueError, TypeError, OverflowError):
        return None


class FirstTouchMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "GET" and not request.user.is_authenticated and (request.GET.get("utm_campaign") or request.GET.get("ref")):
            try:
                namespace = resolve(request.path_info).namespace
            except Resolver404:
                namespace = ""
            if namespace in ("website", "accounts"):
                self.capture(request)
                from apps.platform_admin.referrals import capture_referral_touch
                capture_referral_touch(request)
        return self.get_response(request)

    @staticmethod
    def capture(request):
        now = timezone.now()
        if valid_touch(request.session.get(SESSION_KEY), now):
            return
        source = request.GET.get("utm_source", "")
        code = request.GET.get("utm_campaign", "")
        medium = request.GET.get("utm_medium", "")
        if not CODE.fullmatch(source) or not CODE.fullmatch(code):
            return
        today = timezone.localdate(now)
        campaign = MarketingCampaign.objects.filter(
            code=code, status="active", starts_on__lte=today, ends_on__gte=today,
            channel_ref__code=source, channel_ref__is_active=True,
        ).first()
        if campaign:
            request.session[SESSION_KEY] = {"campaign": campaign.pk, "channel": campaign.channel_ref_id,
                "source": source, "code": code, "medium": medium if MEDIUM.fullmatch(medium) else "", "at": now.isoformat()}


def capture_registration_attribution(*, request, salon):
    data = request.session.get(SESSION_KEY)
    ts = valid_touch(data, timezone.now())
    if ts is None:
        return None
    campaign = MarketingCampaign.objects.filter(pk=data.get("campaign"), code=data["code"],
        channel_ref_id=data.get("channel"), channel_ref__code=data["source"]).first()
    if campaign is None:
        return None
    record, _ = RegistrationAttribution.objects.get_or_create(salon=salon, defaults={
        "campaign": campaign, "channel_id": campaign.channel_ref_id, "touched_at": ts,
        "source": data["source"], "campaign_code": data["code"], "medium": data.get("medium", ""),
    })
    return record


def attribution_metrics(*, days=30, now=None):
    now = now or timezone.now()
    start = timezone.localdate(now)-timedelta(days=days-1)
    registrations = RegistrationAttribution.objects.filter(created_at__date__gte=start, created_at__lte=now)
    purchase = PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("salon_id"),
        status="verified", verified_at__gte=OuterRef("created_at"), verified_at__lte=now)
    registrations = registrations.annotate(purchased=Exists(purchase))
    rows = list(registrations.order_by().values("campaign__name", "campaign_code", "source").annotate(
        registered=Count("pk"), buyers=Count("pk", filter=Q(purchased=True)),
    ).order_by("-registered", "campaign_code")[:50])
    return {"days": days, "rows": rows, "registered": registrations.count(),
            "buyers": registrations.filter(purchased=True).count()}


def dashboard_data(request):
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in {"7", "30", "90"} else 30
    now = timezone.now()
    start = timezone.localdate(now) - timedelta(days=days-1)
    base = RegistrationAttribution.objects.filter(created_at__date__gte=start, created_at__lte=now)
    # Coverage denominator is deliberately unavailable until an explicit registration
    # event exists for every signup (the legacy verification has no salon FK).
    purchase = PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("salon_id"),
        status="verified", verified_at__gte=OuterRef("created_at"), verified_at__lte=now).order_by("verified_at", "pk")
    base = base.annotate(purchased=Exists(purchase), first_purchase=Subquery(purchase.values("verified_at")[:1]))
    registered = base.count()
    buyers = base.filter(purchased=True).count()
    qs = base.select_related("salon", "campaign", "channel")
    campaigns = list(base.order_by("campaign__name", "campaign_id").values_list("campaign_id", "campaign__name").distinct())
    sources = list(base.order_by("source").values_list("source", flat=True).distinct())
    mediums = list(base.order_by("medium").values_list("medium", flat=True).distinct())
    q = request.GET.get("q", "").strip()[:100]
    campaign = request.GET.get("campaign", "")
    source = request.GET.get("source", "")
    medium = request.GET.get("medium", "")
    paid = request.GET.get("paid", "")
    if campaign in {str(pk) for pk, name in campaigns}:
        qs = qs.filter(campaign_id=int(campaign))
    else:
        campaign = ""
    if source in sources and source:
        qs = qs.filter(source=source)
    else:
        source = ""
    if medium == "__missing__":
        qs = qs.filter(medium="")
    elif medium in mediums and medium:
        qs = qs.filter(medium=medium)
    else:
        medium = ""
    if paid in ("yes", "no"):
        qs = qs.filter(purchased=paid == "yes")
    else:
        paid = ""
    if q:
        qs = qs.filter(Q(salon__name__icontains=q)|Q(campaign__name__icontains=q)|Q(campaign_code__icontains=q)|Q(source__icontains=q))
    filters = {k:v for k,v in dict(days=days,q=q,campaign=campaign,source=source,medium=medium,paid=paid).items() if v}
    view = "records" if request.GET.get("view") == "records" else "summary"
    filters["view"] = view
    query = urlencode(filters)
    grouped = qs.order_by().values("campaign_id","campaign__name","campaign_code","source","medium").annotate(
        registered=Count("pk"),buyers=Count("pk",filter=Q(purchased=True))).order_by("-registered","campaign_id","source","medium","campaign_code")
    page = Paginator(qs.order_by("-created_at","-pk") if view == "records" else grouped, 25).get_page(request.GET.get("page"))
    detail = None
    raw_detail = request.GET.get("detail","")
    if raw_detail.isascii() and raw_detail.isdigit() and len(raw_detail)<18:
        detail = get_object_or_404(qs, pk=int(raw_detail))
    return dict(days=days, registered=registered, buyers=buyers, coverage=None, unattributed=None,
        campaigns=[(str(pk),name) for pk,name in campaigns], sources=sources, mediums=[m for m in mediums if m],
        missing_medium=base.filter(medium="").count(), q=q, campaign=campaign, source=source, medium=medium,
        paid=paid, view=view, query=query, page=page, detail=detail,
        has_filters=bool(q or campaign or source or medium or paid))


@platform_required
@require_GET
def dashboard(request):
    return render(request, "platform_admin/marketing_attribution.html", dashboard_data(request))
