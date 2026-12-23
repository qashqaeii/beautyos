"""Global identity resolution. Cross-tenant results are internal only."""
from django.db.models import Q

from apps.staff.models import SpecialistGuestLink, StaffProfile


def specialist_user_id(profile):
    if profile.membership_id:
        return profile.membership.user_id
    if profile.guest_id:
        return SpecialistGuestLink.objects.filter(
            guest_id=profile.guest_id,
            specialist_accepted_at__isnull=False,
            salon_accepted_at__isnull=False,
            revoked_at__isnull=True,
        ).values_list("user_id", flat=True).first()
    return None


def profile_ids_for_user(user_id):
    return StaffProfile.objects.filter(
        Q(membership__user_id=user_id) |
        Q(guest__specialist_link__user_id=user_id,
          guest__specialist_link__specialist_accepted_at__isnull=False,
          guest__specialist_link__salon_accepted_at__isnull=False,
          guest__specialist_link__revoked_at__isnull=True)
    ).values_list("pk", flat=True)


def specialist_profile_ids(profile):
    """Include historical profiles so existing bookings are not silently lost."""
    user_id = specialist_user_id(profile)
    if user_id is None:
        return StaffProfile.objects.filter(pk=profile.pk).values_list("pk", flat=True)
    return StaffProfile.objects.filter(
        Q(pk=profile.pk) | Q(pk__in=profile_ids_for_user(user_id))
    ).values_list("pk", flat=True)
