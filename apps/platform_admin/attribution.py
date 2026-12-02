"""First eligible campaign touch in the existing session, no third-party trackers."""
from datetime import datetime, timedelta
import re
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import render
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


@platform_required
@require_GET
def dashboard(request):
    raw = request.GET.get("days", "30")
    return render(request, "platform_admin/marketing_attribution.html",
        attribution_metrics(days=int(raw) if raw in {"7", "30", "90"} else 30))
