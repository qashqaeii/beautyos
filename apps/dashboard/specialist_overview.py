"""The salon specialist uses the same agenda as the independent workspace."""
from django.utils import timezone

from apps.dashboard.specialist_agenda import dashboard_agenda


def build_overview(user, profile, start, end, location=""):
    if (profile.membership_id is None or profile.membership.user_id != user.pk
            or not profile.membership.is_active or not profile.is_active or profile.is_deleted):
        return None
    return dashboard_agenda(user, timezone.localtime(start).date(), location)
