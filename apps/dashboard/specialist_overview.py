"""Cross-salon summary, restricted to the specialist's own identity."""
from django.db.models import Count, Q
from apps.appointments.models import Appointment
from apps.staff.identity import specialist_profile_ids
from apps.staff.models import SpecialistLocation, SpecialistBusyTime, StaffProfile


def build_overview(user, profile, start, end, location=""):
    if profile.membership_id is None or profile.membership.user_id != user.pk:
        return None
    profiles = StaffProfile.objects.filter(pk__in=specialist_profile_ids(profile))
    salons = list(profiles.filter(is_active=True, is_deleted=False, salon__is_active=True).order_by("salon__name").values("salon_id", "salon__name").distinct())
    selected = next((row for row in salons if str(row["salon_id"]) == location), None)
    rows = Appointment.objects.filter(
        staff_id__in=profiles.values("pk"), start_at__lt=end, end_at__gt=start,
    ).exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW])
    if selected:
        rows = rows.filter(salon_id=selected["salon_id"])
    stats = rows.aggregate(total=Count("pk"), completed=Count("pk", filter=Q(status=Appointment.Status.COMPLETED)))
    blocks = SpecialistBusyTime.objects.filter(user=user, start_at__lt=end, end_at__gt=start)
    return {
        "salons": salons, "selected": str(selected["salon_id"]) if selected else "",
        "personal_count": SpecialistLocation.objects.filter(user=user, is_active=True).count(),
        "total": stats["total"], "completed": stats["completed"],
        "remaining": stats["total"] - stats["completed"],
        "block_count": blocks.count(),
        "rows": rows.select_related("salon").order_by("start_at", "pk")[:8],
    }
