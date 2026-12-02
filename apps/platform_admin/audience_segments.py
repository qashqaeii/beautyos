"""Read-only, overlapping audience groups based on observed platform facts."""
from datetime import timedelta
from django.db.models import Exists, OuterRef, Q, Subquery, Count
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformActivityEvent, PlatformSubscriptionOrder, SalonSubscription, MarketingCampaign
from apps.salons.models import Salon

LABELS = {
    "new": "سالن‌های جدید (۳۰ روز)",
    "setup": "راه‌اندازی ناتمام",
    "trial": "آزمایشی معتبر",
    "unpaid_active": "فعالیت اخیر بدون خرید تأییدشده",
    "paid_active": "خریدار دارای اشتراک معتبر",
    "renewal": "اشتراک فعال نزدیک انقضا",
    "expired_buyer": "خریدار با اشتراک پایان‌یافته",
    "declining": "فعالیت دوره قبل بدون رویداد اخیر",
    "no_events": "بدون سابقه رویداد ثبت‌شده",
    "repeat": "دارای حداقل دو خرید تأییدشده",
}


def audience_queryset(now=None):
    now=now or timezone.now()
    recent=now-timedelta(days=30)
    earlier=recent-timedelta(days=30)
    events=PlatformActivityEvent.objects.filter(salon_id=OuterRef("pk"),occurred_at__lte=now)
    orders=PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("pk"),status="verified",verified_at__lte=now)
    subscriptions=SalonSubscription.objects.filter(salon_id=OuterRef("pk"))
    valid=subscriptions.filter(status="active",starts_at__lte=now,ends_at__gt=now)
    return Salon.objects.filter(is_active=True,created_at__lte=now).select_related(
        "settings","platform_subscription","registration_attribution__campaign").annotate(
        recent_event=Exists(events.filter(occurred_at__gte=recent)),
        prior_event=Exists(events.filter(occurred_at__gte=earlier,occurred_at__lt=recent)),
        any_event=Exists(events), paid=Exists(orders),
        repeat_paid=Exists(orders.order_by("pk")[1:2]),
        last_event_at=Subquery(events.order_by("-occurred_at","-pk").values("occurred_at")[:1]),
        valid_subscription=Exists(valid),
        near_expiry=Exists(valid.filter(ends_at__lte=now+timedelta(days=7))),
        trial_valid=Exists(subscriptions.filter(status="trial",starts_at__lte=now,ends_at__gt=now,trial_ends_at__gt=now)),
        ended=Exists(subscriptions.filter(ends_at__lte=now)),
    )


def segment_rules(now):
    return {
        "new": Q(created_at__gte=now-timedelta(days=30)),
        "setup": Q(settings__onboarding_completed_at__isnull=True),
        "trial": Q(trial_valid=True),
        "unpaid_active": Q(recent_event=True,paid=False),
        "paid_active": Q(paid=True,valid_subscription=True),
        "renewal": Q(near_expiry=True),
        "expired_buyer": Q(paid=True,ended=True),
        "declining": Q(prior_event=True,recent_event=False),
        "no_events": Q(any_event=False),
        "repeat": Q(repeat_paid=True),
    }


@platform_required
@require_GET
def dashboard(request):
    now=timezone.now()
    qs=audience_queryset(now)
    campaign=request.GET.get("campaign","")
    if campaign.isascii() and campaign.isdigit() and len(campaign)<=18:
        qs=qs.filter(registration_attribution__campaign_id=int(campaign))
    else:
        campaign=""
    q=request.GET.get("q","").strip()[:120]
    if q:
        qs=qs.filter(Q(name__icontains=q)|Q(city__icontains=q))
    rules=segment_rules(now)
    counts=qs.aggregate(total=Count("pk"),**{key:Count("pk",filter=rule) for key,rule in rules.items()})
    segment=request.GET.get("segment","")
    if segment in rules:
        qs=qs.filter(rules[segment])
    else:
        segment=""
    return render(request,"platform_admin/audience_segments.html",{
        "segments":[{"key":key,"label":label,"count":counts[key]} for key,label in LABELS.items()],
        "total":counts["total"],"segment":segment,"q":q,"campaign":campaign,
        "campaigns":MarketingCampaign.objects.order_by("name","pk"),
        "page":Paginator(qs.order_by("-created_at","pk"),25).get_page(request.GET.get("page")),
    })
