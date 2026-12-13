"""Read-only dated presence projections; no recurring work-hour fabrication."""
from datetime import datetime, timedelta
from collections import defaultdict

from django.utils import timezone
from apps.appointments.models import Appointment
from apps.salons.models import SalonMembership, SalonWorkHours
from apps.salons.entitlements import entitlements_for
from apps.staff.models import GuestVisit
from apps.staff.guest_booking import guest_booking_enabled


def guest_calendar_context(request, first, last, selected_day=None, staff_id=None):
    membership = request.membership
    salon = request.salon
    if not membership or membership.role != SalonMembership.Role.OWNER or not entitlements_for(salon).is_solo:
        return {}
    visits = GuestVisit.scoped(salon).filter(day__range=(first, last), cancelled=False,
        guest__salon=salon).select_related("guest", "guest__staff_profile").order_by("day", "start_time", "pk")
    if staff_id:
        visits = visits.filter(guest__staff_profile__pk=staff_id)
    visits = list(visits)
    counts = defaultdict(int)
    by_day = defaultdict(list)
    hours = {row.weekday: row for row in SalonWorkHours.objects.filter(salon=salon)}
    occupied = defaultdict(list)
    for row in Appointment.scoped(salon).filter(guest_visit_id__in=[v.pk for v in visits],
            status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED]).values("guest_visit_id", "start_at", "end_at"):
        occupied[row["guest_visit_id"]].append((row["start_at"], row["end_at"]))
    tz = timezone.get_current_timezone()
    for visit in visits:
        counts[visit.day] += 1
        start = timezone.make_aware(datetime.combine(visit.day, visit.start_time), tz)
        end = timezone.make_aware(datetime.combine(visit.day, visit.end_time), tz)
        opening = hours.get((visit.day.weekday()+2)%7)
        if hours and (not opening or opening.is_closed):
            end = start
        elif opening:
            start = max(start, timezone.make_aware(datetime.combine(visit.day, opening.start_time), tz))
            end = min(end, timezone.make_aware(datetime.combine(visit.day, opening.end_time), tz))
        cursor = max(start, timezone.now())
        gaps = []
        for left, right in sorted(occupied[visit.pk]):
            if left > cursor and cursor < end:
                gaps.append((cursor, min(left, end)))
            cursor = max(cursor, right)
        if cursor < end:
            gaps.append((cursor, end))
        profile = getattr(visit.guest, "staff_profile", None)
        by_day[visit.day].append({
            "visit": visit, "free_minutes": sum(max(0, int((b-a).total_seconds()//60)) for a,b in gaps) if visit.guest.is_active else 0,
            "gaps": gaps if visit.guest.is_active else [],
            "can_book": bool(guest_booking_enabled() and profile and profile.is_active and not profile.is_deleted and visit.guest.is_active and gaps),
            "profile_id": profile.pk if profile else None,
        })
    return {"guest_calendar": True, "guest_presence_counts": dict(counts),
            "guest_presence_by_day": dict(by_day), "guest_day_presence": by_day.get(selected_day, []),
            "guest_booking_released": guest_booking_enabled()}
