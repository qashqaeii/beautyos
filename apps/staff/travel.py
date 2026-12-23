"""Private, symmetric transition buffers for different workplaces.

The specialist chooses a minimum; a personal location may require more.
Same-site appointments can remain adjacent. Private blocks with no defined
workplace are not extended. Only opaque time intervals leave this module.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.appointments.models import Appointment
from apps.staff.identity import profile_ids_for_user, specialist_profile_ids, specialist_user_id
from apps.staff.models import SpecialistBusyTime, SpecialistTravelPolicy

MAX_MINUTES = 1440
ACTIVE_STATUSES = (Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN)


def travel_minutes_for(user_id):
    return SpecialistTravelPolicy.objects.filter(user_id=user_id).values_list("minutes", flat=True).first() or 0


@transaction.atomic
def save_travel_policy(*, actor, minutes):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied
    if not isinstance(minutes, int) or isinstance(minutes, bool) or not 0 <= minutes <= MAX_MINUTES:
        raise ValidationError("زمان رفت‌وآمد باید بین صفر تا ۱۴۴۰ دقیقه باشد.")
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    row, _ = SpecialistTravelPolicy.objects.update_or_create(user=actor, defaults={"minutes": minutes})
    return row


def _bounded(minutes):
    return min(MAX_MINUTES, max(0, minutes or 0))


def _intervals(*, user_id, profile_ids, start, end, salon_id=None,
               location_id=None, location_minutes=0, exclude_appointment_id=None):
    default_minutes = travel_minutes_for(user_id) if user_id is not None else 0
    # Include bookings just outside the query window whose buffers reach it.
    horizon = timedelta(minutes=MAX_MINUTES if user_id is not None else 0)
    base = max(default_minutes, _bounded(location_minutes))
    rows = Appointment.objects.filter(
        staff_id__in=profile_ids, status__in=ACTIVE_STATUSES,
        start_at__lt=end + horizon, end_at__gt=start - horizon,
    )
    if exclude_appointment_id is not None:
        rows = rows.exclude(pk=exclude_appointment_id)
    for left, right, venue in rows.values_list("start_at", "end_at", "salon_id"):
        buffer = timedelta(minutes=0 if salon_id == venue else base)
        if left - buffer < end and right + buffer > start:
            yield left - buffer, right + buffer

    if user_id is None:
        return
    blocks = SpecialistBusyTime.objects.filter(
        user_id=user_id, start_at__lt=end + horizon, end_at__gt=start - horizon,
    ).values_list(
        "start_at", "end_at", "specialistpersonalappointment__location_id",
        "specialistpersonalappointment__location__travel_minutes",
    )
    for left, right, venue, minutes in blocks:
        buffer = timedelta(minutes=max(base, _bounded(minutes)) if venue is not None and venue != location_id else 0)
        if left - buffer < end and right + buffer > start:
            yield left - buffer, right + buffer


def salon_busy_intervals(profile, start, end, exclude_appointment_id=None):
    return _intervals(
        user_id=specialist_user_id(profile), profile_ids=specialist_profile_ids(profile),
        start=start, end=end, salon_id=profile.salon_id,
        exclude_appointment_id=exclude_appointment_id,
    )


def personal_busy_intervals(user_id, location, start, end):
    return _intervals(
        user_id=user_id, profile_ids=profile_ids_for_user(user_id),
        start=start, end=end, location_id=location.pk,
        location_minutes=location.travel_minutes,
    )
