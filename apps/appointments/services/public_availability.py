"""Bounded public availability projections. Final writes still revalidate under lock."""
from datetime import timedelta
from django.utils import timezone
from apps.appointments.services.scheduling import iter_day_slots


def public_slots(salon, staff, service, day, *, earliest=None):
    today = timezone.localdate()
    if not today <= day <= today + timedelta(days=365):
        return []
    if staff.salon_id != salon.pk or service.salon_id != salon.pk:
        return []
    if earliest is None:
        earliest = timezone.now() + timedelta(minutes=getattr(getattr(salon, "settings", None), "booking_lead_time_minutes", 60))
    return [slot for slot in iter_day_slots(staff, day, service.duration_minutes) if slot >= earliest]


def availability_window(salon, staff, service, day):
    """Seven selectable days and a bounded 28-day next-opening search."""
    today = timezone.localdate()
    last = today + timedelta(days=365)
    earliest = timezone.now() + timedelta(minutes=getattr(getattr(salon, "settings", None), "booking_lead_time_minutes", 60))
    cache = {}
    def slots_for(d):
        if d not in cache:
            cache[d] = public_slots(salon, staff, service, d, earliest=earliest)
        return cache[d]
    days = []
    for offset in range(7):
        d = day + timedelta(days=offset)
        if d > last:
            break
        slots = slots_for(d)
        days.append({"value": d, "selected": offset == 0, "available": bool(slots)})
    nearest = None
    for offset in range(28):
        d = day + timedelta(days=offset)
        if d > last:
            break
        slots = slots_for(d)
        if slots:
            nearest = slots[0]
            break
    return {"days": days, "slots": slots_for(day), "nearest": nearest}
