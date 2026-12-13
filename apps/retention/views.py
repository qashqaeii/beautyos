from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q, OuterRef, Subquery, Count
from apps.appointments.models import Appointment
from apps.core.utils.phone import normalize_iran_mobile, display_iran_mobile
from apps.salons.permissions_policy import P_APPOINTMENT_CREATE
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.retention.models import FollowUp
from apps.retention.services import sync_follow_up_queue, open_queue
from apps.salons.permissions_policy import P_MARKETING_MANAGE, P_CUSTOMER_VIEW, P_APPOINTMENT_VIEW, has_permission
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions import require_role


def _parse_open_item_id(request) -> int | None:
    raw = request.GET.get("open")
    if not raw:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
def follow_up_queue(request):
    if request.method == "POST" and request.POST.get("action") == "sync":
        sync_follow_up_queue(request.salon)
        messages.success(request, "صف پیگیری به‌روز شد.")
        return redirect("retention:queue")
    # Refresh derived follow-up records before rendering the queue.
    if request.method == "GET":
        sync_follow_up_queue(request.salon)
    base = FollowUp.scoped(request.salon).filter(customer__is_deleted=False, customer__salon=request.salon)
    queue = open_queue(request.salon)
    today = timezone.localdate()
    tab = request.GET.get("tab", "open")
    if tab not in ("open", "snoozed", "done"):
        tab = "open"
    open_item_id = _parse_open_item_id(request)
    if open_item_id:
        tab = "open"
    stats = {
        "open": queue.count(),
        "high": queue.filter(priority=FollowUp.Priority.HIGH).count(),
        "done": base.filter(status=FollowUp.Status.DONE).count(),
        "snoozed": base.filter(status=FollowUp.Status.SNOOZED).count(),
    }
    items = queue if tab == "open" else base.filter(status=tab).order_by("-updated_at", "-pk")
    query = (request.GET.get("q") or "").strip()[:100]
    priority = request.GET.get("priority", "")
    if query:
        items = items.filter(Q(customer__full_name__icontains=query) | Q(customer__phone__icontains=query) | Q(reason__icontains=query))
    if priority in FollowUp.Priority.values:
        items = items.filter(priority=priority)
    else:
        priority = ""
    latest = Appointment.scoped(request.salon).filter(customer_id=OuterRef("customer_id"), status=Appointment.Status.COMPLETED).order_by("-start_at", "-pk")
    items = items.select_related("customer").annotate(last_visit=Subquery(latest.values("start_at")[:1]), last_service=Subquery(latest.values("service__name")[:1]))
    page = Paginator(items, 12).get_page(request.GET.get("page"))
    rows = list(page.object_list)
    customer_ids = [item.customer_id for item in rows]
    history = base.filter(customer_id__in=customer_ids, status=FollowUp.Status.DONE)
    counts = dict(history.values("customer_id").annotate(total=Count("pk")).values_list("customer_id", "total"))
    latest_done = {}
    for record in history.order_by("customer_id", "-updated_at", "-pk").values("customer_id", "result_note", "updated_at").iterator():
        latest_done.setdefault(record["customer_id"], record)
    for item in rows:
        item.completed_followups = counts.get(item.customer_id, 0)
        item.latest_followup = latest_done.get(item.customer_id)
        item.contact_phone = ""
        item.display_phone = ""
        try:
            number = normalize_iran_mobile(item.customer.phone)
            if number.startswith("+989"):
                item.display_phone = display_iran_mobile(number)
                if item.customer.marketing_consent:
                    item.contact_phone = number
        except ValueError:
            pass
        item.draft_note = request.session.get(f"followup_draft_{item.pk}", "")
    page.object_list = rows
    opened = queue.filter(pk=open_item_id).select_related("customer").first() if open_item_id and 0 < open_item_id < 2**63 else None
    from apps.salons.entitlements import entitlements_for
    solo_marketing = entitlements_for(request.salon).is_solo and request.membership.role == SalonMembership.Role.OWNER and has_permission(request.membership, P_MARKETING_MANAGE)
    marketing_summary = None
    club_summary = None
    can_offer_voucher = False
    analytics = None
    segment_page = None
    segment = ""
    segment_label = ""
    segment_query = ""
    segment_consent = ""
    if solo_marketing:
        from apps.retention.solo_marketing import solo_marketing_summary, segment_customers, SEGMENT_LABELS
        now = timezone.now()
        marketing_summary = solo_marketing_summary(request.salon, now=now)
        from apps.salons.permissions_policy import P_LOYALTY_MANAGE
        if has_permission(request.membership, P_LOYALTY_MANAGE):
            from apps.loyalty.solo import solo_club_summary
            club_summary = solo_club_summary(request.salon)
            can_offer_voucher = True
        if request.GET.get("analytics") in ("30", "60", "90"):
            from apps.retention.solo_analytics import marketing_analytics
            analytics = marketing_analytics(request.salon, days=int(request.GET["analytics"]), now=now, include_loyalty=can_offer_voucher)
        segment = request.GET.get("marketing_segment", "")
        if segment in SEGMENT_LABELS:
            segment_label = SEGMENT_LABELS[segment]
            segment_query = request.GET.get("marketing_q", "").strip()[:100]
            segment_consent = request.GET.get("consent", "")
            if segment_consent not in ("yes", "no"):
                segment_consent = ""
            segment_page = Paginator(segment_customers(request.salon, segment, query=segment_query, consent=segment_consent, now=now), 12).get_page(request.GET.get("marketing_page"))
            from apps.retention.revisit import revisit_recommendations
            segment_rows = list(segment_page.object_list)
            recommendations = revisit_recommendations(request.salon, segment_rows, now=now)
            for customer in segment_rows:
                customer.revisit = recommendations.get(customer.pk)
            segment_page.object_list = segment_rows
        else:
            segment = ""
    return render(request, "retention/queue.html", {
        "solo_marketing": solo_marketing, "marketing_summary": marketing_summary, "club_summary": club_summary, "can_offer_voucher": can_offer_voucher, "analytics": analytics,
        "marketing_segment": segment, "marketing_segment_label": segment_label,
        "marketing_page": segment_page, "marketing_query": segment_query, "marketing_consent": segment_consent,
        "items": page, "page": page, "page_item_ids": [item.pk for item in rows], "can_book": has_permission(request.membership, P_APPOINTMENT_CREATE), "stats": stats, "tab": tab, "query": query,
        "priority": priority, "priority_choices": FollowUp.Priority.choices,
        "can_marketing": has_permission(request.membership, P_MARKETING_MANAGE),
        "queue_count": stats["open"], "snoozed_count": stats["snoozed"],
        "opened": opened, "open_item_id": opened.pk if opened else None,
        "open_draft_note": request.session.get(f"followup_draft_{open_item_id}", "") if opened else "",
    })


@salon_required
@require_role(SalonMembership.Role.RECEPTIONIST)
@transaction.atomic
def follow_up_done(request, pk):
    workspace = (request.method == "POST" and request.POST.get("origin") == "reception_workspace"
                 and request.membership.role == SalonMembership.Role.RECEPTIONIST
                 and has_permission(request.membership, P_CUSTOMER_VIEW)
                 and has_permission(request.membership, P_APPOINTMENT_VIEW))
    destination = "dashboard:home" if workspace else "retention:queue"
    item = get_object_or_404(FollowUp.scoped(request.salon).filter(customer__is_deleted=False, customer__salon=request.salon).select_for_update(), pk=pk)
    if request.method == "POST" and item.status == FollowUp.Status.OPEN:
        if request.POST.get("action")=="snooze":
            item.status=FollowUp.Status.SNOOZED
            item.next_follow_up_at=timezone.localdate()+timedelta(days=7)
            item.save(update_fields=["status","next_follow_up_at","updated_at"])
            messages.success(request,"پیگیری برای ۷ روز به تعویق افتاد.")
            return redirect(destination)
        raw_note = request.POST.get("result_note", "")
        note = raw_note.strip()[:2000]
        if not note:
            messages.error(request, "نتیجه تماس یا اقدام بعدی را وارد کنید.")
            request.session[f"followup_draft_{pk}"] = raw_note
            return redirect(f"{reverse('retention:queue')}?open={pk}")
        item.status = FollowUp.Status.DONE
        item.result_note = note
        item.save(update_fields=["status", "result_note", "updated_at"])
        request.session.pop(f"followup_draft_{pk}", None)
        messages.success(request, "پیگیری ثبت شد.")
    return redirect(destination)
