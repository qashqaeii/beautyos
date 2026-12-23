"""Read-only dated presence projections; no recurring work-hour fabrication."""
from datetime import datetime, time, timedelta
from collections import defaultdict

from django.utils import timezone
from apps.appointments.models import Appointment
from apps.salons.models import SalonMembership, SalonWorkHours
from apps.salons.entitlements import entitlements_for
from apps.staff.models import GuestVisit, SpecialistBusyTime, StaffTimeOff
from apps.staff.identity import specialist_profile_ids, specialist_user_id
from apps.staff.guest_booking import guest_booking_enabled


def guest_calendar_context(request, first, last, selected_day=None, staff_id=None):
    membership = request.membership
    salon = request.salon
    if not membership or membership.role != SalonMembership.Role.OWNER or not entitlements_for(salon).is_solo:
        return {}
    visits = GuestVisit.scoped(salon).filter(day__range=(first, last), cancelled=False,
        guest__salon=salon).select_related("guest", "guest__staff_profile", "guest__specialist_link").order_by("day", "start_time", "pk")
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
    range_start = timezone.make_aware(datetime.combine(first, time.min), tz)
    range_end = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min), tz)
    global_availability = {}

    def busy_intervals(profile):
        """Return times only, never other salons' customer or service data."""
        if profile.pk not in global_availability:
            profile_ids = list(specialist_profile_ids(profile))
            intervals = list(Appointment.objects.filter(
                staff_id__in=profile_ids,
                status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
                start_at__lt=range_end, end_at__gt=range_start,
            ).values_list("start_at", "end_at"))
            user_id = specialist_user_id(profile)
            if user_id is not None:
                intervals.extend(SpecialistBusyTime.objects.filter(
                    user_id=user_id, start_at__lt=range_end, end_at__gt=range_start,
                ).values_list("start_at", "end_at"))
            leaves = list(StaffTimeOff.objects.filter(
                staff_id__in=profile_ids, start_date__lte=last, end_date__gte=first,
            ).values_list("start_date", "end_date", "start_time", "end_time"))
            global_availability[profile.pk] = intervals, leaves
        return global_availability[profile.pk]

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
        profile = getattr(visit.guest, "staff_profile", None)
        link = getattr(visit.guest, "specialist_link", None)
        available_identity = visit.guest.is_active and (link is None or link.is_confirmed)
        if profile and (not profile.is_active or profile.is_deleted):
            available_identity = False
        if not available_identity:
            end = start

        intervals = list(occupied[visit.pk])
        if profile and available_identity:
            busy, leaves = busy_intervals(profile)
            intervals.extend(busy)
            for first_day, last_day, leave_start, leave_end in leaves:
                if first_day <= visit.day <= last_day:
                    if leave_start is None or leave_end is None:
                        intervals.append((start, end))
                    else:
                        intervals.append((
                            timezone.make_aware(datetime.combine(visit.day, leave_start), tz),
                            timezone.make_aware(datetime.combine(visit.day, leave_end), tz),
                        ))

        cursor = max(start, timezone.now())
        gaps = []
        for left, right in sorted(intervals):
            if right <= cursor or left >= end:
                continue
            if left > cursor and cursor < end:
                gaps.append((cursor, min(left, end)))
            cursor = max(cursor, right)
        if cursor < end:
            gaps.append((cursor, end))
        by_day[visit.day].append({
            "visit": visit, "free_minutes": sum(max(0, int((b-a).total_seconds()//60)) for a,b in gaps),
            "gaps": gaps,
            "can_book": bool(guest_booking_enabled() and profile and available_identity and gaps),
            "profile_id": profile.pk if profile else None,
        })
    return {"guest_calendar": True, "guest_presence_counts": dict(counts),
            "guest_presence_by_day": dict(by_day), "guest_day_presence": by_day.get(selected_day, []),
            "guest_booking_released": guest_booking_enabled()}
