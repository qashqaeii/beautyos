"""Owner-only, read-only plan comparison. No checkout endpoint."""
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_SALON_SETTINGS, require_permission
from apps.platform_admin.solo_upgrade import upgrade_preview
from apps.platform_admin.upgrade_pricing import simulate_upgrade


@salon_required
@require_permission(P_SALON_SETTINGS)
@require_GET
def upgrade(request):
    now = timezone.now()
    preview = upgrade_preview(request.salon, membership=request.membership, now=now)
    if preview is None:
        raise PermissionDenied
    selected = None
    quote = None
    raw = request.GET.get("plan", "")
    if raw:
        selected = next((p for p in preview["plans"] if str(p.pk) == raw), None)
        if selected is None:
            from django.http import Http404
            raise Http404
        quote = simulate_upgrade(salon=request.salon, membership=request.membership,
                                 target_plan_id=selected.pk, now=now)
    response = render(request, "settings/solo_upgrade.html", {
        "upgrade": preview, "selected_plan": selected, "quote": quote,
    })
    response["Cache-Control"] = "private, no-store"
    return response
