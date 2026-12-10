"""Waitlist booking uses the existing transactional scheduling service."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import create_appointment, iter_day_slots, SchedulingError
from apps.customers.models import Customer
from apps.staff.models import StaffProfile
from apps.services.models import Service
from apps.waitlist.models import WaitlistEntry

ACTIVE = [Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN]


def customer_conflict(salon, customer_id, start, end):
    return Appointment.scoped(salon).filter(customer_id=customer_id, status__in=ACTIVE,
        start_at__lt=end, end_at__gt=start).exists()


def overdue_service(salon, staff_id, now):
    return Appointment.scoped(salon).filter(staff_id=staff_id, status=Appointment.Status.CHECKED_IN,
        service_started_at__isnull=False, end_at__lte=now).exists()


def suggested_slots(salon, entry, today, now):
    if entry.status != WaitlistEntry.Status.OPEN or entry.customer.is_deleted or entry.customer.salon_id != salon.pk:
        return []
    service = entry.service
    if service.salon_id != salon.pk or not service.is_active or service.is_deleted or service.duration_minutes <= 0:
        return []
    day = entry.preferred_date or today
    if not today <= day <= today + timedelta(days=30):
        return []
    staff = StaffProfile.scoped(salon).filter(is_active=True, is_deleted=False, is_bookable=True, services=service)
    if entry.preferred_staff_id:
        staff = staff.filter(pk=entry.preferred_staff_id)
    rows = []
    for person in staff.order_by("display_name", "pk")[:15]:
        if day == today and overdue_service(salon, person.pk, now):
            continue
        for start in iter_day_slots(person, day, service.duration_minutes):
            if entry.preferred_time and timezone.localtime(start).time() != entry.preferred_time:
                continue
            end = start + timedelta(minutes=service.duration_minutes)
            if not customer_conflict(salon, entry.customer_id, start, end):
                rows.append({"staff": person, "start": start, "end": end, "iso": start.isoformat()})
                break
    return sorted(rows, key=lambda row: row["start"])[:3]


@transaction.atomic
def book_entry(*, salon, entry_id, staff_id, start, actor):
    entry = WaitlistEntry.scoped(salon).select_for_update().get(pk=entry_id)
    if entry.status != WaitlistEntry.Status.OPEN or entry.appointment_id:
        raise SchedulingError("این درخواست دیگر فعال نیست.")
    if timezone.is_naive(start):
        raise SchedulingError("زمان رزرو نامعتبر است.")
    day = timezone.localtime(start).date()
    today = timezone.localdate()
    if not today <= day <= today + timedelta(days=30):
        raise SchedulingError("تاریخ رزرو خارج از محدوده مجاز است.")
    if entry.preferred_date and entry.preferred_date != day:
        raise SchedulingError("تاریخ با درخواست مشتری مطابقت ندارد.")
    if entry.preferred_time and timezone.localtime(start).time() != entry.preferred_time:
        raise SchedulingError("ساعت شروع با درخواست مشتری مطابقت ندارد.")
    if entry.preferred_staff_id and entry.preferred_staff_id != staff_id:
        raise SchedulingError("متخصص با درخواست مشتری مطابقت ندارد.")
    # Keep the same staff lock order as ordinary scheduling.
    staff = StaffProfile.scoped(salon).select_for_update().get(pk=staff_id)
    customer = Customer.scoped(salon).select_for_update().get(pk=entry.customer_id, is_deleted=False)
    service = Service.scoped(salon).get(pk=entry.service_id, is_active=True, is_deleted=False)
    if service.duration_minutes <= 0:
        raise SchedulingError("مدت خدمت نامعتبر است.")
    end = start + timedelta(minutes=service.duration_minutes)
    if day == today and overdue_service(salon, staff.pk, timezone.now()):
        raise SchedulingError("خدمت جاری متخصص با تأخیر مواجه است.")
    if customer_conflict(salon, customer.pk, start, end):
        raise SchedulingError("مشتری در این بازه نوبت دیگری دارد.")
    appt = create_appointment(salon=salon, customer=customer, staff=staff, service=service,
        start=start, actor=actor, notes="رزرو از لیست انتظار")
    entry.appointment = appt
    entry.status = WaitlistEntry.Status.BOOKED
    entry.save(update_fields=["appointment", "status", "updated_at"])
    return appt
