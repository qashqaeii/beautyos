"""Read-only specialist commission report; salon accounting remains authoritative."""
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Sum, Q
from apps.staff.models import StaffProfile
from django.http import HttpResponseNotAllowed
from django.shortcuts import render
from apps.commissions.models import CommissionEntry, CommissionSettlement
from apps.staff.identity import specialist_profile_ids


def render_collaboration_finance(request, profile):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    if profile is not None and (not profile.membership_id or profile.membership.user_id != request.user.pk):
        raise PermissionDenied
    ids = specialist_profile_ids(profile) if profile is not None else StaffProfile.objects.filter(Q(membership__user=request.user)|Q(guest__specialist_link__user=request.user, guest__specialist_link__specialist_accepted_at__isnull=False, guest__specialist_link__salon_accepted_at__isnull=False, guest__specialist_link__revoked_at__isnull=True)).values("pk")
    entries = CommissionEntry.objects.filter(staff_id__in=ids).exclude(status=CommissionEntry.Status.VOID)
    settlements = CommissionSettlement.objects.filter(staff_id__in=ids)
    groups = list(entries.order_by().values("salon_id", "salon__name").annotate(
        earned=Sum("commission_amount_toman"), settled=Sum("settled_amount_toman")
    ).order_by("salon__name", "salon_id"))
    for group in groups:
        group["remaining"] = group["earned"] - group["settled"]
    selected = next((g for g in groups if str(g["salon_id"]) == request.GET.get("salon", "")), None)
    if selected:
        entries = entries.filter(salon_id=selected["salon_id"])
        settlements = settlements.filter(salon_id=selected["salon_id"])
    totals = entries.aggregate(earned=Sum("commission_amount_toman"), settled=Sum("settled_amount_toman"))
    earned, settled = totals["earned"] or 0, totals["settled"] or 0
    return render(request, "dashboard/specialist_collaboration_finance.html", {
        "specialist_layout": "layouts/independent_specialist.html" if profile is None else "layouts/app_shell.html", "profile": profile, "groups": groups, "selected": str(selected["salon_id"]) if selected else "",
        "earned": earned, "settled": settled, "remaining": earned-settled,
        "page": Paginator(settlements.select_related("salon").order_by("-settled_at", "-pk"), 15).get_page(request.GET.get("page")),
    })
