from datetime import date, datetime, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.staff.models import SpecialistBusyTime, StaffProfile, StaffTimeOff, StaffWorkHours
from apps.salons.models import Salon, SalonWorkHours
from apps.staff.identity import specialist_profile_ids, specialist_user_id


class SchedulingError(ValidationError):
    pass


def _local_weekday(d: date) -> int:
    return (d.weekday() + 2) % 7


def staff_is_available(staff: StaffProfile, start: datetime, end: datetime) -> None:
    if not staff.is_active or not staff.is_bookable or staff.is_deleted or not staff.membership_id or not staff.membership.is_active or staff.membership.salon_id != staff.salon_id:
        raise SchedulingError("متخصص در دسترس نیست.")

    local_start = timezone.localtime(start)
    local_end = timezone.localtime(end)
    if local_end <= local_start or local_end.date() != local_start.date():
        raise SchedulingError("بازه زمانی نامعتبر است.")

    if local_start < timezone.localtime():
        raise SchedulingError("رزرو در گذشته مجاز نیست.")

    weekday = _local_weekday(local_start.date())
    hours = StaffWorkHours.objects.filter(staff=staff, weekday=weekday).first()
    if hours is None or hours.is_closed:
        raise SchedulingError("در این روز سالن برای این متخصص تعطیل است.")
    if local_start.time() < hours.start_time or local_end.time() > hours.end_time:
        raise SchedulingError("خارج از ساعت کاری متخصص است.")

    salon_hours_qs = SalonWorkHours.objects.filter(salon_id=staff.salon_id)
    opening = salon_hours_qs.filter(weekday=weekday).first()
    if (opening is None and salon_hours_qs.exists()) or (opening and opening.is_closed):
        raise SchedulingError("سالن در این روز تعطیل است.")
    if opening and (
        local_start.time() < opening.start_time or local_end.time() > opening.end_time
    ):
        raise SchedulingError("خارج از ساعات فعالیت سالن است.")

    if StaffTimeOff.objects.filter(
        staff_id__in=specialist_profile_ids(staff), start_date__lte=local_start.date(), end_date__gte=local_start.date(),
    ).filter(Q(start_time__isnull=True) | Q(start_time__lt=local_end.time(), end_time__gt=local_start.time())).exists():
        raise SchedulingError("متخصص در مرخصی است.")


def has_overlap(salon, staff_id, start: datetime, end: datetime, exclude_id=None) -> bool:
    staff = StaffProfile.scoped(salon).filter(pk=staff_id).first()
    if staff is None:
        return True
    qs = Appointment.objects.filter(
        staff_id__in=specialist_profile_ids(staff),
        status__in=[
            Appointment.Status.PENDING,
            Appointment.Status.CONFIRMED,
            Appointment.Status.CHECKED_IN,
        ],
        start_at__lt=end,
        end_at__gt=start,
    )
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    user_id = specialist_user_id(staff)
    return qs.exists() or (user_id is not None and SpecialistBusyTime.objects.filter(
        user_id=user_id, start_at__lt=end, end_at__gt=start,
    ).exists())


def _lock_booking_identity(salon, staff):
    """Serialize identity changes and guest bookings in user -> salon order.

    If consent changed while acquiring locks, fail closed; never acquire a
    new user lock after a salon lock (that can deadlock against acceptance).
    """
    user_id = specialist_user_id(staff)
    if user_id is not None:
        get_user_model().objects.select_for_update().get(pk=user_id)
    if staff.guest_id:
        Salon.objects.select_for_update().get(pk=salon.pk)
        if specialist_user_id(staff) != user_id:
            raise SchedulingError("وضعیت همکاری متخصص تغییر کرده است؛ دوباره تلاش کنید.")


@transaction.atomic
def create_appointment(
    *,
    salon,
    customer,
    staff: StaffProfile,
    service,
    start: datetime,
    actor=None,
    source=Appointment.Source.INTERNAL,
    notes: str = "",
    status=None,
):
    if staff.salon_id != salon.pk or service.salon_id != salon.pk or customer.salon_id != salon.pk:
        raise SchedulingError("داده‌ها متعلق به این سالن نیستند.")

    if timezone.is_naive(start):
        raise SchedulingError("زمان شروع رزرو باید دارای منطقه زمانی باشد.")

    # Serialize bookings across memberships of the same authenticated specialist.
    # Keep the existing salon/profile locks for unlinked guest providers.
    _lock_booking_identity(salon, staff)
    staff = StaffProfile.scoped(salon).select_for_update().filter(pk=staff.pk).first()
    from apps.customers.models import Customer
    from apps.services.models import Service
    customer = Customer.scoped(salon).select_for_update().filter(pk=customer.pk, is_deleted=False).first()
    service = Service.scoped(salon).filter(pk=service.pk, is_active=True, is_deleted=False).first()
    if staff is None or customer is None or service is None:
        raise SchedulingError("اطلاعات رزرو دیگر معتبر نیست.")
    if source == Appointment.Source.PUBLIC:
        from apps.appointments.public_booking import validate_public_booking_prerequisites
        validate_public_booking_prerequisites(salon=salon, staff=staff, service=service, start=start)
    if not staff.services.filter(pk=service.pk).exists():
        raise SchedulingError("این متخصص این خدمت را ارائه نمی‌دهد.")
    if service.duration_minutes <= 0:
        raise SchedulingError("مدت خدمت معتبر نیست.")
    end = start + timedelta(minutes=service.duration_minutes)
    guest_visit = None
    if staff.guest_id:
        from apps.staff.guest_booking import validate_guest_booking
        guest_visit = validate_guest_booking(salon=salon, profile=staff, service=service, start=start, end=end, actor=actor, source=source)
    else:
        staff_is_available(staff, start, end)

    if StaffTimeOff.objects.filter(
        staff_id__in=specialist_profile_ids(staff),
        start_date__lte=timezone.localtime(start).date(),
        end_date__gte=timezone.localtime(start).date(),
    ).filter(Q(start_time__isnull=True) | Q(start_time__lt=timezone.localtime(end).time(), end_time__gt=timezone.localtime(start).time())).exists():
        raise SchedulingError("متخصص در این بازه در دسترس نیست.")

    if has_overlap(salon, staff.pk, start, end):
        raise SchedulingError("این بازه با نوبت دیگری تداخل دارد.")

    if Appointment.scoped(salon).filter(customer=customer,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
        start_at__lt=end, end_at__gt=start).exists():
        raise SchedulingError("مشتری در این بازه نوبت دیگری دارد.")

    appt = Appointment.objects.create(
        salon=salon,
        customer=customer,
        staff=staff,
        guest_visit=guest_visit,
        service=service,
        start_at=start,
        end_at=end,
        price_toman=service.price_toman,
        source=source,
        notes=notes,
        status=status or Appointment.Status.CONFIRMED,
    )

    if appt.status == Appointment.Status.CONFIRMED:
        from apps.retention.automation import queue_appointment_event
        queue_appointment_event(appt, "confirmation")

    from apps.customers.models import CustomerActivity
    from apps.customers.services import log_activity

    log_activity(
        salon=salon,
        customer=customer,
        activity_type=CustomerActivity.ActivityType.APPOINTMENT,
        title="رزرو نوبت",
        description=f"{service.name} — {timezone.localtime(start).strftime('%Y-%m-%d %H:%M')}",
        actor=actor,
        entity_type="appointment",
        entity_id=str(appt.pk),
    )
    return appt


def iter_day_slots(staff: StaffProfile, day: date, service_duration: int, step_minutes=15):
    if not staff.is_active or not staff.is_bookable or staff.is_deleted or not staff.membership_id or not staff.membership.is_active or staff.membership.salon_id != staff.salon_id or service_duration <= 0 or step_minutes <= 0:
        return
    weekday = _local_weekday(day)
    hours = StaffWorkHours.objects.filter(staff=staff, weekday=weekday, is_closed=False).first()
    if not hours:
        return

    salon_hours_qs = SalonWorkHours.objects.filter(salon_id=staff.salon_id)
    opening = salon_hours_qs.filter(weekday=weekday).first()
    if (opening is None and salon_hours_qs.exists()) or (opening and opening.is_closed):
        return

    leaves = list(StaffTimeOff.objects.filter(
        staff_id__in=specialist_profile_ids(staff), start_date__lte=day, end_date__gte=day
    ).values_list("start_time", "end_time"))
    if any(a is None for a, b in leaves):
        return

    tz = timezone.get_current_timezone()
    start_time = max(hours.start_time, opening.start_time) if opening else hours.start_time
    end_time = min(hours.end_time, opening.end_time) if opening else hours.end_time
    cursor = timezone.make_aware(datetime.combine(day, start_time), tz)
    day_end = timezone.make_aware(datetime.combine(day, end_time), tz)
    duration = timedelta(minutes=service_duration)

    busy = list(Appointment.objects.filter(
        staff_id__in=specialist_profile_ids(staff),
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
        start_at__lt=day_end, end_at__gt=cursor,
    ).order_by("start_at").values_list("start_at", "end_at"))
    user_id = specialist_user_id(staff)
    if user_id is not None:
        busy.extend(SpecialistBusyTime.objects.filter(
            user_id=user_id, start_at__lt=day_end, end_at__gt=cursor,
        ).values_list("start_at", "end_at"))
    now = timezone.now()
    while cursor + duration <= day_end:
        slot_end = cursor + duration
        if (
            cursor >= now
            and not any(
                a < slot_end and b > cursor
                for a, b in busy
            )
            and not any(
                a < timezone.localtime(slot_end).time()
                and b > timezone.localtime(cursor).time()
                for a, b in leaves
            )
        ):
            yield cursor
        cursor += timedelta(minutes=step_minutes)


@transaction.atomic
def reschedule_appointment(*, salon, appointment_id, start: datetime, actor=None):
    """Move an active appointment without exposing or modifying another tenant's data.

    Acquire the specialist identity lock before the appointment row, matching
    create_appointment's lock order for concurrent cross-salon bookings.
    """
    if timezone.is_naive(start):
        raise SchedulingError("زمان شروع رزرو باید دارای منطقه زمانی باشد.")

    # Resolve the identity only from the requesting salon, then re-read all
    # mutable state under locks. Foreign appointment identifiers are rejected.
    existing = Appointment.scoped(salon).select_related("staff").filter(pk=appointment_id).first()
    if existing is None:
        raise SchedulingError("نوبت یافت نشد.")
    _lock_booking_identity(salon, existing.staff)

    appointment = Appointment.scoped(salon).select_for_update().select_related(
        "staff", "service"
    ).filter(pk=appointment_id).first()
    if appointment is None:
        raise SchedulingError("نوبت یافت نشد.")
    if appointment.status not in (
        Appointment.Status.PENDING,
        Appointment.Status.CONFIRMED,
    ):
        raise SchedulingError("این نوبت قابل جابه‌جایی نیست.")
    staff = StaffProfile.scoped(salon).select_for_update().filter(pk=appointment.staff_id).first()
    if staff is None or not staff.is_active or staff.is_deleted:
        raise SchedulingError("متخصص در دسترس نیست.")
    if appointment.source == Appointment.Source.PUBLIC:
        from apps.appointments.public_booking import validate_public_booking_prerequisites
        validate_public_booking_prerequisites(
            salon=salon, staff=staff, service=appointment.service, start=start,
        )
    if not staff.services.filter(pk=appointment.service_id).exists():
        raise SchedulingError("این متخصص این خدمت را ارائه نمی‌دهد.")
    duration = appointment.end_at - appointment.start_at
    if duration <= timedelta(0):
        raise SchedulingError("مدت نوبت معتبر نیست.")
    end = start + duration
    if staff.guest_id:
        from apps.staff.guest_booking import validate_guest_booking
        try:
            visit = validate_guest_booking(
                salon=salon, profile=staff, service=appointment.service,
                start=start, end=end, actor=actor, source=appointment.source,
            )
        except ValidationError as exc:
            raise SchedulingError(exc.messages) from exc
    else:
        staff_is_available(staff, start, end)
        visit = None
    local_start = timezone.localtime(start)
    local_end = timezone.localtime(end)
    if StaffTimeOff.objects.filter(
        staff_id__in=specialist_profile_ids(staff),
        start_date__lte=local_start.date(),
        end_date__gte=local_start.date(),
    ).filter(
        Q(start_time__isnull=True)
        | Q(start_time__lt=local_end.time(), end_time__gt=local_start.time())
    ).exists():
        raise SchedulingError("متخصص در مرخصی است.")
    if has_overlap(salon, staff.pk, start, end, exclude_id=appointment.pk):
        raise SchedulingError("این بازه با نوبت دیگری تداخل دارد.")
    if Appointment.scoped(salon).filter(
        customer_id=appointment.customer_id,
        status__in=[
            Appointment.Status.PENDING,
            Appointment.Status.CONFIRMED,
            Appointment.Status.CHECKED_IN,
        ],
        start_at__lt=end, end_at__gt=start,
    ).exclude(pk=appointment.pk).exists():
        raise SchedulingError("مشتری در این بازه نوبت دیگری دارد.")
    appointment.start_at = start
    appointment.end_at = end
    appointment.guest_visit = visit
    appointment.save(update_fields=["start_at", "end_at", "guest_visit", "updated_at"])
    return appointment
