from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from apps.salons.models import SalonMembership
from django.shortcuts import redirect
from django.urls import reverse


def salon_required(view_func):
    @wraps(view_func)
    @login_required
    def _wrapped(request, *args, **kwargs):
        if request.salon is None:
            return redirect(reverse("salons_onboarding:create"))
        membership = getattr(request, "membership", None)
        if (membership is None or not membership.is_active
                or membership.user_id != request.user.pk
                or membership.salon_id != request.salon.pk):
            raise PermissionDenied
        # Fail closed for stale team memberships after a commercial downgrade.
        # Keep records intact; only owner access is allowed in the Solo product.
        from apps.salons.entitlements import entitlements_for
        if membership.role != SalonMembership.Role.OWNER and entitlements_for(request.salon).is_solo:
            raise PermissionDenied("این پلن فقط برای مالک کسب‌وکار در دسترس است.")
        # Support workers have a deliberately narrow workspace. Deny other
        # tenant endpoints even if a legacy view lacks its own role check.
        if membership.role == SalonMembership.Role.SUPPORT:
            route = getattr(getattr(request, "resolver_match", None), "view_name", "")
            if route != "dashboard:home":
                raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return _wrapped
