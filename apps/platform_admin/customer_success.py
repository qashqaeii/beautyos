"""Observable customer health, not a predictive churn model."""
from datetime import timedelta
from django.db.models import Count, Max, Q
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformActivityEvent, SalonSubscription, SupportTicket
from apps.salons.models import Salon


def health_snapshot(*, now=None):
    now = now or timezone.now()
    start = now - timedelta(days=30)
    previous = start - timedelta(days=30)
    events = PlatformActivityEvent.objects.filter(occurred_at__lt=now)
    activity = {r["salon_id"]: r for r in events.order_by().values("salon_id").annotate(
        last=Max("occurred_at"),
        recent=Count("pk", filter=Q(occurred_at__gte=start)),
        previous=Count("pk", filter=Q(occurred_at__gte=previous, occurred_at__lt=start)),
    )}
    tickets = dict(SupportTicket.objects.filter(status__in=["open", "in_progress"])
                   .order_by().values("salon_id").annotate(n=Count("pk")).values_list("salon_id", "n"))
    subscriptions = {s.salon_id: s for s in SalonSubscription.objects.all()}
    rows = []
    for salon in Salon.objects.select_related("settings").order_by("name", "pk").iterator():
        signals = activity.get(salon.pk, {})
        setup = bool(getattr(getattr(salon, "settings", None), "onboarding_completed_at", None))
        sub = subscriptions.get(salon.pk)
        recent = signals.get("recent", 0)
        prior = signals.get("previous", 0)
        open_tickets = tickets.get(salon.pk, 0)
        valid = bool(sub and sub.status == SalonSubscription.Status.ACTIVE and sub.starts_at <= now < sub.ends_at)
        expiring = bool(valid and sub.ends_at <= now + timedelta(days=7))
        reasons = []
        if not setup:
            reasons.append("راه‌اندازی ناقص")
        if prior and not recent:
            reasons.append("افت فعالیت ثبت‌شده")
        if open_tickets:
            reasons.append("پشتیبانی باز")
        if expiring:
            reasons.append("انقضای اشتراک تا ۷ روز")
        if sub and sub.status != SalonSubscription.Status.CANCELED and sub.ends_at <= now:
            reasons.append("پایان تاریخ اشتراک")
        if not salon.is_active:
            segment = "disabled"
        elif reasons:
            segment = "attention"
        elif recent:
            segment = "active"
        else:
            segment = "unknown"
        # Missing event coverage is not evidence of inactivity. No score when no events.
        score = None
        if signals.get("last") and salon.is_active:
            score = (25 if setup else 0) + (40 if recent else 0) + (20 if valid else 0) + (15 if not open_tickets else 0)
        rows.append(dict(salon=salon, setup=setup, recent=recent, previous=prior,
                         last=signals.get("last"), tickets=open_tickets, valid=valid,
                         expiring=expiring, segment=segment, score=score, reasons=reasons))
    return rows


@platform_required
@require_GET
def dashboard(request):
    rows = health_snapshot()
    labels = {"attention": "نیازمند پیگیری", "active": "فعال مشاهده‌شده",
              "unknown": "بدون رویداد اخیر و بدون نشانه دیگر", "disabled": "غیرفعال اداری"}
    counts = {key: sum(row["segment"] == key for row in rows) for key in labels}
    cohort = [row for row in rows if row["previous"]]
    retained = sum(bool(row["recent"]) for row in cohort)
    segment = request.GET.get("segment", "")
    q = request.GET.get("q", "").strip()[:120]
    filtered = [row for row in rows if (segment not in labels or row["segment"] == segment)
                and (not q or q.casefold() in row["salon"].name.casefold())]
    filtered.sort(key=lambda r: (r["segment"] != "attention", -len(r["reasons"]), r["salon"].name, str(r["salon"].pk)))
    return render(request, "platform_admin/customer_success.html", {
        "total": len(rows), "setup": sum(row["setup"] for row in rows),
        "expiring": sum(row["expiring"] for row in rows), "counts": counts,
        "segments": [(key, label, counts[key]) for key, label in labels.items()],
        "segment": segment if segment in labels else "", "q": q,
        "page": Paginator(filtered, 25).get_page(request.GET.get("page")),
        "cohort": len(cohort), "retained": retained,
        "retention": round(100 * retained / len(cohort), 1) if cohort else None,
    })
