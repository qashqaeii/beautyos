"""Context builders for the reception specialists directory."""

from __future__ import annotations

from datetime import date, timedelta

from django.utils import timezone
from apps.appointments.services.scheduling import iter_day_slots
from apps.appointments.models import Appointment
from apps.dashboard.role_services import day_bounds
from django.db.models import Count

from apps.appointments.services.calendar_day_grid import staff_color_class
from apps.staff.models import StaffProfile, StaffTimeOff, StaffWorkHours


def _local_weekday(d: date) -> int:
    return (d.weekday() + 2) % 7


def _on_leave(staff: StaffProfile, day: date) -> bool:
    return StaffTimeOff.objects.filter(
        staff=staff,
        start_date__lte=day,
        end_date__gte=day,
        start_time__isnull=True,
    ).exists()


def _hours_for_day(staff: StaffProfile, day: date) -> StaffWorkHours | None:
    weekday = _local_weekday(day)
    return staff.work_hours.filter(weekday=weekday).first()


def today_hours_label(staff: StaffProfile, today: date) -> tuple[str, str]:
    """Return (kind, label) where kind is status|leave|closed|none."""
    if _on_leave(staff, today):
        return "leave", "مرخصی"
    hours = _hours_for_day(staff, today)
    if hours is None:
        return "none", "ساعت کاری ثبت نشده"
    if hours.is_closed:
        return "closed", "تعطیل"
    return (
        "open",
        f"{hours.start_time.strftime('%H:%M')}–{hours.end_time.strftime('%H:%M')}",
    )


def build_specialist_rows(
    profiles: list[StaffProfile],
    *,
    week_start: date,
    today: date | None = None,
) -> list[dict]:
    today = today or timezone.localdate()
    from apps.dashboard.receptionist_workspace import specialist_status_rows
    salon = profiles[0].salon if profiles else None
    statuses = {r["staff"].pk: r for r in specialist_status_rows(salon, today, timezone.now())} if salon else {}
    start, end = day_bounds(today)
    counts = dict(Appointment.scoped(salon).filter(staff_id__in=[p.pk for p in profiles], start_at__gte=start, start_at__lt=end).exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]).values("staff_id").annotate(total=Count("pk")).values_list("staff_id", "total")) if salon else {}
    rows = []
    for profile in profiles:
        services = list(
            sorted((s for s in profile.services.all() if s.is_active and not s.is_deleted and s.salon_id == profile.salon_id), key=lambda s: s.name)
        )
        kind, today_label = today_hours_label(profile, today)
        status = statuses.get(profile.pk, {"key": "off", "label": "غیرقابل رزرو"})
        valid_services = [s for s in services if s.duration_minutes > 0]
        configured = any(not h.is_closed and h.start_time < h.end_time for h in profile.work_hours.all())
        next_slot = None
        if profile.is_bookable and valid_services and configured:
            duration = min(s.duration_minutes for s in valid_services)
            for offset in range(7):
                next_slot = next(iter(iter_day_slots(profile, today + timedelta(days=offset), duration)), None)
                if next_slot:
                    break
        reason = ("رزرو غیرفعال است" if not profile.is_bookable else
                  "خدمت قابل رزرو تعریف نشده" if not valid_services else
                  "برنامه کاری ثبت نشده" if not configured else
                  "در هفت روز آینده ظرفیت یافت نشد" if not next_slot else "")
        week_lines = []
        for offset in range(7):
            day = week_start + timedelta(days=offset)
            if _on_leave(profile, day):
                hours_text = "مرخصی"
            else:
                wh = _hours_for_day(profile, day)
                if wh is None:
                    hours_text = "ثبت نشده"
                elif wh.is_closed:
                    hours_text = "تعطیل"
                else:
                    hours_text = (
                        f"{wh.start_time.strftime('%H:%M')}–{wh.end_time.strftime('%H:%M')}"
                    )
            day_name = StaffWorkHours.Weekday(offset).label
            from apps.core.utils.dates import to_jalali

            week_lines.append(
                {
                    "day_name": day_name,
                    "jalali": to_jalali(day),
                    "hours_text": hours_text,
                    "is_today": day == today,
                }
            )
        rows.append(
            {
                "profile": profile,
                "services": services,
                "service_count": len(services),
                "service_extra": max(0, len(services) - 3),
                "color_class": staff_color_class(profile.pk),
                "schedule_configured": configured,
                "today_kind": kind,
                "today_label": today_label,
                "week_lines": week_lines,
                "can_reserve": profile.is_bookable and bool(valid_services) and configured,
                "reserve_reason": reason,
                "next_slot": next_slot,
                "status_key": status["key"],
                "status_label": status["label"],
                "appointment_count": counts.get(profile.pk, 0),
            }
        )
    return rows