"""Activate a working owner without changing identity or managerial permissions."""
from django.db import transaction
from django.core.exceptions import PermissionDenied, ValidationError
from apps.salons.models import Salon, SalonMembership, SalonWorkHours
from apps.staff.models import StaffProfile, StaffWorkHours


@transaction.atomic
def activate_owner_profile(*, salon, user):
    Salon.objects.select_for_update().get(pk=salon.pk)
    membership = SalonMembership.objects.select_for_update().filter(
        salon=salon, user=user, role=SalonMembership.Role.OWNER, is_active=True
    ).first()
    if not membership:
        raise PermissionDenied
    profile, created = StaffProfile.objects.get_or_create(
        membership=membership,
        defaults={"salon": salon, "display_name": (user.full_name or str(user))[:120],
                  "is_active": True, "is_bookable": False},
    )
    if profile.salon_id != salon.pk:
        raise ValidationError("پروفایل کاری متعلق به سالن دیگری است.")
    if profile.is_deleted:
        profile.is_deleted = False
        profile.is_active = True
        profile.is_bookable = False
        profile.save(update_fields=["is_deleted", "is_active", "is_bookable", "updated_at"])
    elif not profile.is_active:
        profile.is_active = True
        profile.save(update_fields=["is_active", "updated_at"])
    # Copy only explicit opening hours on first setup; never overwrite a schedule.
    if not profile.work_hours.exists():
        for row in SalonWorkHours.objects.filter(salon=salon):
            StaffWorkHours.objects.create(salon=salon, staff=profile, weekday=row.weekday,
                start_time=row.start_time, end_time=row.end_time, is_closed=row.is_closed)
    return profile
