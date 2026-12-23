"""One account-scoped, privacy-preserving agenda for both specialist workspaces."""
from datetime import datetime, timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.dashboard.role_services import day_bounds
from apps.staff.models import (
    GuestVisit, SpecialistBusyTime, SpecialistGuestLink, SpecialistLocation,
    SpecialistPersonalAppointment, StaffProfile, StaffTimeOff,
)

SALON_STATUSES = (
    Appointment.Status.PENDING, Appointment.Status.CONFIRMED,
    Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED,
)
KINDS = ("salon", "personal", "blocked", "presence", "leave")
LABELS = {
    "salon": "نوبت سالن", "personal": "نوبت شخصی", "blocked": "زمان شخصی مسدود",
    "presence": "حضور مهمان", "leave": "مرخصی",
}


def _require_user(user):
    if not user.is_authenticated or not user.is_active:
        raise PermissionDenied


def active_guest_links(user):
    _require_user(user)
    return SpecialistGuestLink.objects.filter(
        user=user, guest__is_active=True, guest__salon__is_active=True,
        salon_accepted_at__isnull=False, specialist_accepted_at__isnull=False,
        revoked_at__isnull=True,
    )


def active_profiles(user):
    """Display scope, intentionally stricter than the booking conflict ledger."""
    _require_user(user)
    return StaffProfile.objects.filter(
        is_active=True, is_deleted=False, salon__is_active=True,
    ).filter(
        Q(membership__user=user, membership__is_active=True,
          membership__salon_id=F("salon_id")) |
        Q(guest__is_active=True, guest__salon_id=F("salon_id"),
          guest__specialist_link__in=active_guest_links(user)),
    )


def agenda_scope(user, location=""):
    profiles = active_profiles(user)
    links = active_guest_links(user)
    formal = profiles.filter(membership__isnull=False)
    venues = dict(formal.values_list("salon_id", "salon__name"))
    venues.update(dict(links.values_list("guest__salon_id", "guest__salon__name")))
    personal = SpecialistLocation.objects.filter(user=user, is_active=True)
    options = [{"key": "salon:" + str(pk), "label": name} for pk, name in
               sorted(venues.items(), key=lambda item: (item[1], item[0]))]
    options += [{"key": "personal:" + str(pk), "label": name + " · شخصی"}
                for pk, name in personal.values_list("pk", "name")]
    options.append({"key": "blocked", "label": "فقط زمان‌های شخصی مسدود"})
    # Keep old salon-only bookmarks working, but never accept a foreign id.
    wanted = str(location or "")
    keys = {row["key"] for row in options}
    if "salon:" + wanted in keys:
        wanted = "salon:" + wanted
    selected = wanted if wanted in keys else ""
    return {
        "user_id": user.pk, "profiles": profiles, "links": links, "options": options, "selected": selected,
        "formal_count": formal.values("salon_id").distinct().count(),
        "guest_count": links.count(), "personal_count": personal.count(),
        "pending_count": SpecialistGuestLink.objects.filter(
            user=user, guest__is_active=True, guest__salon__is_active=True,
            salon_accepted_at__isnull=False, specialist_accepted_at__isnull=True,
            revoked_at__isnull=True,
        ).count(),
    }


def _row(kind, start, end, title, status="", location_key="", **extra):
    return {
        "kind": kind, "start": start, "end": end, "title": title, "status": status,
        "label": LABELS[kind], "location_key": location_key, **extra,
    }


def agenda_rows(user, start, end, scope):
    """Return plain display rows; no cross-salon appointment/customer objects."""
    _require_user(user)
    if scope.get("user_id") != user.pk:
        raise PermissionDenied
    if end <= start:
        return []
    profiles, links = scope["profiles"], scope["links"]
    appointments = Appointment.objects.filter(
        staff_id__in=profiles.values("pk"), start_at__lt=end, end_at__gt=start,
        salon_id=F("staff__salon_id"), status__in=SALON_STATUSES,
    ).values_list("start_at", "end_at", "salon_id", "salon__name", "status", "staff__guest_id")
    statuses = dict(Appointment.Status.choices)
    rows = [
        _row("salon", left, right, venue, statuses.get(status, status),
             "salon:" + str(salon_id), collaboration="مهمان" if guest else "رسمی",
             completed=status == Appointment.Status.COMPLETED)
        for left, right, salon_id, venue, status, guest in appointments
    ]

    personal = SpecialistPersonalAppointment.objects.filter(
        user=user, is_cancelled=False, start_at__lt=end, end_at__gt=start,
        customer__user=user, service__user=user, location__user=user,
    ).select_related("customer", "service", "location")
    rows.extend(
        _row("personal", a.start_at, a.end_at, a.customer.full_name,
             a.service.name + " · " + a.location.name, "personal:" + str(a.location_id),
             appointment_id=a.pk)
        for a in personal
    )
    blocks = SpecialistBusyTime.objects.filter(
        user=user, start_at__lt=end, end_at__gt=start,
        specialistpersonalappointment__isnull=True,
    )
    rows.extend(_row("blocked", b.start_at, b.end_at, b.note or "زمان شخصی",
                     location_key="blocked", block_id=b.pk) for b in blocks)

    first = timezone.localtime(start).date()
    last = timezone.localtime(end - timedelta(microseconds=1)).date()
    tz = timezone.get_current_timezone()

    visits = GuestVisit.objects.filter(
        guest_id__in=links.values("guest_id"), salon_id=F("guest__salon_id"),
        cancelled=False, day__range=(first, last),
    ).values_list("day", "start_time", "end_time", "salon_id", "salon__name")
    for day, left, right, venue_id, venue in visits:
        left = timezone.make_aware(datetime.combine(day, left), tz)
        right = timezone.make_aware(datetime.combine(day, right), tz)
        if left < end and right > start:
            rows.append(_row("presence", left, right, venue, "حضور ثبت‌شده؛ نه نوبت مشتری",
                             "salon:" + str(venue_id)))

    leaves = StaffTimeOff.objects.filter(
        staff_id__in=profiles.values("pk"), salon_id=F("staff__salon_id"),
        start_date__lte=last, end_date__gte=first,
    ).values_list("start_date", "end_date", "start_time", "end_time", "salon_id", "salon__name")
    for first_day, last_day, left, right, venue_id, venue in leaves:
        if left is not None and right is not None:
            left = timezone.make_aware(datetime.combine(first_day, left), tz)
            right = timezone.make_aware(datetime.combine(last_day, right), tz)
        else:
            left, _ = day_bounds(first_day)
            _, right = day_bounds(last_day)
        if left < end and right > start:
            rows.append(_row("leave", max(left, start), min(right, end), venue,
                             "مرخصی ثبت‌شده", "salon:" + str(venue_id)))

    if scope["selected"]:
        rows = [row for row in rows if row["location_key"] == scope["selected"]]
    rows.sort(key=lambda row: (row["start"], row["kind"], row["end"], row["title"]))
    return rows


def agenda_counts(rows):
    return {kind: sum(row["kind"] == kind for row in rows) for kind in KINDS}


def dashboard_agenda(user, day, location="", *, independent=False):
    scope = agenda_scope(user, location)
    start, end = day_bounds(day)
    _, horizon = day_bounds(day + timedelta(days=13))
    all_rows = agenda_rows(user, start, horizon, scope)
    today_rows = [row for row in all_rows if row["start"] < end and row["end"] > start]
    now = timezone.now()
    next_rows = [row for row in all_rows if row["start"] >= now and not row.get("completed")]
    route = "independent_specialist_section" if independent else "dashboard:specialist_section"
    return {
        "options": scope["options"], "selected": scope["selected"],
        "formal_count": scope["formal_count"], "guest_count": scope["guest_count"],
        "pending_count": scope["pending_count"], "personal_count": scope["personal_count"],
        "counts": agenda_counts(today_rows), "rows": today_rows[:8],
        "more_today": len(today_rows) > 8, "next": next_rows[0] if next_rows else None,
        "upcoming": [row for row in next_rows if row["start"] >= end][:4],
        "calendar_url": reverse(route, kwargs={"section": "calendar"}),
        "locations_url": reverse(route, kwargs={"section": "locations"}),
    }
