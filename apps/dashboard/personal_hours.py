"""Read-only weekly schedule and registered leave for the current specialist."""
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from apps.staff.models import StaffWorkHours, StaffTimeOff, SpecialistRequest


def render_hours(request, profile):
    today = timezone.localdate()
    hours = {row.weekday: row for row in StaffWorkHours.scoped(request.salon).filter(staff=profile)}
    days = []
    total = 0
    working = 0
    for index, label in StaffWorkHours.Weekday.choices:
        row = hours.get(index)
        item = {"label": label, "state": "missing", "today": index == (today.weekday()+2)%7}
        if row:
            start = row.start_time.hour*60 + row.start_time.minute
            end = row.end_time.hour*60 + row.end_time.minute
            if row.is_closed:
                item["state"] = "closed"
            elif end > start:
                minutes = end-start
                total += minutes
                working += 1
                item.update(state="working", start=row.start_time, end=row.end_time,
                            offset=round(start/14.4, 3), width=round(minutes/14.4, 3),
                            duration=f"{minutes//60:02d}:{minutes%60:02d}")
            else:
                item["state"] = "invalid"
        days.append(item)
    leave = StaffTimeOff.scoped(request.salon).filter(staff=profile, end_date__gte=today).order_by("start_date", "pk")
    pending = SpecialistRequest.scoped(request.salon).filter(
        staff=profile, status=SpecialistRequest.Status.PENDING,
        kind__in=[SpecialistRequest.Kind.LEAVE, SpecialistRequest.Kind.SHIFT]).count()
    return render(request, "dashboard/specialist_hours.html", {
        "days": days, "today": today, "week_duration": f"{total//60:02d}:{total%60:02d}",
        "working_days": working, "leave_count": leave.count(), "pending_count": pending,
        "leave_page": Paginator(leave, 5).get_page(request.GET.get("page")),
    })
