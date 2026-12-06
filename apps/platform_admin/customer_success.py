from django.urls import reverse
"""Observable customer health, not a predictive churn model."""
from datetime import timedelta
from django.db.models import Count, Max, Q
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformActivityEvent, SalonSubscription, SupportTicket
from apps.salons.models import Salon, SalonMembership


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
    now = timezone.now()
    rows = health_snapshot(now=now)
    labels = {"active": "فعال مشاهده‌شده", "attention": "نیازمند توجه",
              "unknown": "بدون رویداد اخیر و بدون نشانه دیگر", "disabled": "غیرفعال اداری"}
    icons = {"active": "activity", "attention": "heart-pulse", "unknown": "database", "disabled": "user-round-x"}
    owners = {}
    for member in SalonMembership.objects.filter(
        role__in=[SalonMembership.Role.OWNER, SalonMembership.Role.MANAGER], is_active=True,
    ).select_related("user").order_by("role", "pk"):
        owners.setdefault(member.salon_id, []).append(member.user.full_name)
    open_tasks = set(CustomerSuccessTask.objects.filter(completed_at__isnull=True).values_list("salon_id", flat=True))
    for row in rows:
        salon = row["salon"]
        row["owner_name"] = "، ".join(n for n in owners.get(salon.pk, []) if n)
        row["has_task"] = salon.pk in open_tasks
        row["label"] = labels[row["segment"]]
        reasons = row["reasons"]
        row["kind"] = ("support" if "پشتیبانی باز" in reasons else
                       "renewal" if row["expiring"] or "پایان تاریخ اشتراک" in reasons else
                       "onboarding" if not row["setup"] else "recovery")
    cohort = [row for row in rows if row["previous"]]
    retained = sum(bool(row["recent"]) for row in cohort)
    segment = request.GET.get("segment", "")
    if segment not in labels:
        segment = ""
    q = request.GET.get("q", "").strip()[:120]
    activity = request.GET.get("activity", "")
    if activity not in ("7", "drop"):
        activity = ""
    base = rows
    if activity == "7":
        active_ids = set(PlatformActivityEvent.objects.filter(
            occurred_at__gte=now-timedelta(days=7), occurred_at__lt=now,
            salon__is_active=True).values_list("salon_id", flat=True))
        base = [row for row in base if row["salon"].pk in active_ids]
    elif activity == "drop":
        base = [row for row in base if row["salon"].is_active and row["previous"] and not row["recent"]]
    if q:
        base = [row for row in base if q.casefold() in
                (row["salon"].name + " " + row["owner_name"] + " " + (row["salon"].city or "")).casefold()]
    counts = {key: sum(row["segment"] == key for row in base) for key in labels}
    filtered = [row for row in base if not segment or row["segment"] == segment]
    filtered.sort(key=lambda r: (r["segment"] != "attention", -len(r["reasons"]), r["salon"].name, str(r["salon"].pk)))
    query = urlencode(dict(segment=segment, q=q, activity=activity))
    def segment_url(key):
        return "?" + urlencode(dict(segment=key, q=q, activity=activity)) + "#health-directory"
    return render(request, "platform_admin/customer_success.html", {
        "total": len(rows), "setup": sum(row["setup"] for row in rows),
        "expiring": sum(row["expiring"] for row in rows), "counts": counts,
        "segments": [(key, label, counts[key], icons[key], segment_url(key)) for key, label in labels.items()],
        "segment": segment, "q": q, "activity": activity, "query": query,
        "all_url": segment_url(""), "scope_total": len(base),
        "filters_active": bool(segment or q or activity),
        "page": Paginator(filtered, 25).get_page(request.GET.get("page")),
        "cohort": len(cohort), "retained": retained,
        "retention": round(100 * retained / len(cohort), 1) if cohort else None,
    })


from django import forms
from urllib.parse import urlencode
from apps.core.widgets import JalaliDateWidget
from apps.platform_admin.feedback import FeedbackDateTimeWidget
from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import redirect, get_object_or_404
from django.views.decorators.http import require_http_methods, require_POST
from django.http import HttpResponseBadRequest
from apps.platform_admin.models import CustomerSuccessTask


class FollowupDateTimeWidget(FeedbackDateTimeWidget):
    def __init__(self):
        forms.MultiWidget.__init__(self, [
            JalaliDateWidget(attrs={"portal_target": "#sub-plan-dialog", "aria-label": "تاریخ پیگیری"}),
            forms.TimeInput(format="%H:%M", attrs={"type": "time", "aria-label": "ساعت پیگیری"}),
        ])


class SuccessTaskForm(forms.ModelForm):
    class Meta:
        model = CustomerSuccessTask
        fields = ("salon", "kind", "note", "due_at", "owner")
        labels = {"salon": "سالن", "kind": "نوع پیگیری", "note": "شرح اقدام",
                  "due_at": "زمان پیگیری", "owner": "مسئول"}
        widgets = {"due_at": FollowupDateTimeWidget(),
                   "note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["owner"].queryset = get_user_model().objects.filter(is_active=True, is_superuser=True)
        self.fields["salon"].empty_label = "جستجو و انتخاب سالن"
        self.fields["kind"].choices = [("", "انتخاب نوع پیگیری")] + [(k, label) for k, label in self.fields["kind"].choices if k]
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"
            field.error_messages.update(required="تکمیل این فیلد الزامی است.", invalid="مقدار واردشده معتبر نیست.")


@platform_required
@require_http_methods(["GET", "POST"])
def tasks(request):
    import uuid
    salon = None
    try:
        salon = Salon.objects.filter(pk=uuid.UUID(request.GET.get("salon", ""))).first()
    except (ValueError, TypeError):
        pass
    kind = request.GET.get("kind", "")
    if kind not in CustomerSuccessTask.Kind.values:
        kind = ""
    form = SuccessTaskForm(request.POST if request.method == "POST" else None,
                           initial={"salon": salon, "kind": kind, "owner": request.user})
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        task.created_by = request.user
        with transaction.atomic():
            Salon.objects.select_for_update().get(pk=task.salon_id)
            if CustomerSuccessTask.objects.filter(salon_id=task.salon_id, kind=task.kind, completed_at__isnull=True).exists():
                form.add_error("kind", "برای این سالن و موضوع، پیگیری باز وجود دارد.")
            else:
                task.save()
                return redirect(reverse("platform_admin:success_tasks") + "?" + urlencode({k: request.GET[k] for k in ("salon", "kind", "q", "status") if k in request.GET}))
    qs = CustomerSuccessTask.objects.select_related("salon", "owner")
    if salon:
        qs = qs.filter(salon=salon)
    if kind:
        qs = qs.filter(kind=kind)
    q = request.GET.get("q", "").strip()[:120]
    if q:
        qs = qs.filter(Q(salon__name__icontains=q) | Q(note__icontains=q) | Q(outcome__icontains=q))
    now = timezone.now()
    today = timezone.localdate(now)
    opened = qs.filter(completed_at__isnull=True)
    counts = {
        "open": opened.count(),
        "overdue": opened.filter(due_at__lte=now).count(),
        "today": opened.filter(due_at__date=today).count(),
        "done": qs.filter(completed_at__isnull=False).count(),
    }
    status = request.GET.get("status", "open")
    if status not in ("open", "done", "all", "overdue", "today"):
        status = "open"
    if status == "overdue":
        qs = opened.filter(due_at__lte=now)
    elif status == "today":
        qs = opened.filter(due_at__date=today)
    elif status == "open":
        qs = opened
    elif status == "done":
        qs = qs.filter(completed_at__isnull=False)
    query = dict(kind=kind, q=q, status=status)
    if salon:
        query["salon"] = str(salon.pk)
    query_string = urlencode(query)
    query.pop("status")
    base_query = urlencode(query)
    complete = None
    if request.GET.get("complete") and request.method == "GET" and request.GET.get("new") != "1":
        try:
            complete = CustomerSuccessTask.objects.select_related("salon", "owner").filter(
                pk=request.GET["complete"], completed_at__isnull=True).first()
        except (ValueError, TypeError, forms.ValidationError):
            pass
    return render(request, "platform_admin/success_tasks.html", {
        "form": form, "page": Paginator(qs.order_by("due_at", "pk"), 25).get_page(request.GET.get("page")),
        "salon": salon, "kind": kind, "status": status, "overdue": counts["overdue"], "q": q,
        "kinds": CustomerSuccessTask.Kind.choices, "now": now, "today": today,
        "query": query_string, "base_query": base_query, "complete": complete,
        "has_tasks": CustomerSuccessTask.objects.exists(),
        "filters_active": bool(salon or kind or q or status != "open"),
        "show_form": request.method == "POST" or request.GET.get("new") == "1",
        "cards": [(label, counts[key], icon, key) for key, label, icon in (
            ("open", "پیگیری باز", "clipboard-list"), ("overdue", "سررسیدشده", "clock"),
            ("today", "موعد امروز", "calendar-days"), ("done", "تکمیل‌شده", "check-circle"))],
    })


@platform_required
@require_POST
@transaction.atomic
def complete_task(request, pk):
    task = get_object_or_404(CustomerSuccessTask.objects.select_for_update(), pk=pk)
    if task.completed_at:
        return redirect(reverse("platform_admin:success_tasks") + ("?" + urlencode({k: request.GET[k] for k in ("salon", "kind", "q", "status") if k in request.GET}) if request.GET else ""))
    outcome = request.POST.get("outcome", "").strip()
    if not outcome or len(outcome) > 2000:
        return HttpResponseBadRequest("نتیجه پیگیری الزامی است و حداکثر ۲۰۰۰ نویسه دارد.")
    task.completed_at = timezone.now()
    task.completed_by = request.user
    task.outcome = outcome
    task.save(update_fields=["completed_at", "completed_by", "outcome", "updated_at"])
    return redirect(reverse("platform_admin:success_tasks") + ("?" + urlencode({k: request.GET[k] for k in ("salon", "kind", "q", "status") if k in request.GET}) if request.GET else ""))
