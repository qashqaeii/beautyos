"""Real PostgreSQL race: two salons booking the same authenticated specialist."""
from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta
from threading import Barrier

import pytest
from django.conf import settings
from django.db import connections
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import SchedulingError, create_appointment
from apps.customers.models import Customer
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.models import StaffProfile, StaffWorkHours


@pytest.mark.django_db(transaction=True)
@pytest.mark.skipif("postgresql" not in settings.DATABASES["default"]["ENGINE"], reason="Requires PostgreSQL row locks")
def test_two_salons_cannot_book_same_specialist_simultaneously(salon, salon_b):
    specialist = User.objects.create_user(phone="+989121239951")
    start = timezone.localtime(timezone.now() + timedelta(days=25)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    weekday = (start.date().weekday() + 2) % 7
    workplaces = []
    for index, workplace in enumerate((salon, salon_b)):
        membership = SalonMembership.objects.create(
            salon=workplace, user=specialist, role=SalonMembership.Role.SPECIALIST
        )
        profile = StaffProfile.objects.create(salon=workplace, membership=membership)
        service = Service.objects.create(
            salon=workplace, name=f"خدمت {index}", duration_minutes=60, price_toman=1000
        )
        profile.services.add(service)
        StaffWorkHours.objects.create(
            salon=workplace, staff=profile, weekday=weekday,
            start_time=time(8), end_time=time(20),
        )
        customer = Customer.objects.create(
            salon=workplace, full_name=f"مشتری {index}", phone=f"+98912123996{index}"
        )
        workplaces.append((workplace, customer, profile, service))

    barrier = Barrier(2)

    def book(workplace):
        connections.close_all()
        try:
            salon_obj, customer, profile, service = workplace
            barrier.wait(timeout=15)
            try:
                appointment = create_appointment(
                    salon=salon_obj, customer=customer, staff=profile,
                    service=service, start=start,
                )
                return ("created", appointment.pk)
            except SchedulingError as exc:
                return ("conflict", str(exc))
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, workplaces))
    assert sorted(item[0] for item in results) == ["conflict", "created"], results
    assert Appointment.objects.filter(
        staff__membership__user=specialist, start_at=start,
        status=Appointment.Status.CONFIRMED,
    ).count() == 1
    assert "تداخل" in next(item[1] for item in results if item[0] == "conflict")


@pytest.mark.django_db
def test_cancelled_booking_releases_slot_in_another_salon(salon, salon_b):
    """A cancelled appointment must not remain a global busy slot."""
    specialist = User.objects.create_user(phone="+989121239971")
    start = timezone.localtime(timezone.now() + timedelta(days=26)).replace(
        hour=12, minute=0, second=0, microsecond=0
    )
    weekday = (start.date().weekday() + 2) % 7
    workplaces = []
    for index, workplace in enumerate((salon, salon_b)):
        membership = SalonMembership.objects.create(
            salon=workplace, user=specialist, role=SalonMembership.Role.SPECIALIST
        )
        profile = StaffProfile.objects.create(salon=workplace, membership=membership)
        service = Service.objects.create(
            salon=workplace, name=f"خدمت لغو {index}", duration_minutes=60, price_toman=1000
        )
        profile.services.add(service)
        StaffWorkHours.objects.create(
            salon=workplace, staff=profile, weekday=weekday,
            start_time=time(8), end_time=time(20),
        )
        customer = Customer.objects.create(
            salon=workplace, full_name=f"مشتری لغو {index}", phone=f"+98912123998{index}"
        )
        workplaces.append((workplace, customer, profile, service))

    def book(workplace):
        salon_obj, customer, profile, service = workplace
        return create_appointment(
            salon=salon_obj, customer=customer, staff=profile,
            service=service, start=start,
        )

    first = book(workplaces[0])
    with pytest.raises(SchedulingError, match="تداخل"):
        book(workplaces[1])
    first.cancel()
    second = book(workplaces[1])
    assert second.status == Appointment.Status.CONFIRMED
    assert Appointment.objects.filter(
        staff__membership__user=specialist, start_at=start,
        status=Appointment.Status.CONFIRMED,
    ).count() == 1


@pytest.mark.django_db
def test_other_salon_booking_is_hidden_from_available_slots(salon, salon_b):
    """Reception only sees free/busy, not the foreign customer's identity."""
    from apps.appointments.services.scheduling import iter_day_slots

    specialist = User.objects.create_user(phone="+989121239991")
    start = timezone.localtime(timezone.now() + timedelta(days=27)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    weekday = (start.date().weekday() + 2) % 7
    workplaces = []
    for index, workplace in enumerate((salon, salon_b)):
        membership = SalonMembership.objects.create(
            salon=workplace, user=specialist, role=SalonMembership.Role.SPECIALIST
        )
        profile = StaffProfile.objects.create(salon=workplace, membership=membership)
        service = Service.objects.create(
            salon=workplace, name=f"خدمت ظرفیت {index}",
            duration_minutes=60, price_toman=1000,
        )
        profile.services.add(service)
        StaffWorkHours.objects.create(
            salon=workplace, staff=profile, weekday=weekday,
            start_time=time(8), end_time=time(20),
        )
        customer = Customer.objects.create(
            salon=workplace, full_name=f"مشتری محرمانه {index}",
            phone=f"+98912123999{index + 2}",
        )
        workplaces.append((workplace, customer, profile, service))

    first_salon, first_customer, first_profile, first_service = workplaces[0]
    create_appointment(
        salon=first_salon, customer=first_customer,
        staff=first_profile, service=first_service, start=start,
    )
    other_salon, _, other_profile, _ = workplaces[1]
    available = list(iter_day_slots(other_profile, start.date(), 60))
    assert start not in available
    assert start - timedelta(hours=1) in available
    assert start + timedelta(hours=1) in available
    assert not Appointment.scoped(other_salon).filter(
        staff__membership__user=specialist
    ).exists()


@pytest.mark.django_db
def test_private_busy_block_prevents_booking_in_other_salon(salon):
    """Personal unavailable time blocks the salon without exposing the note."""
    from apps.staff.busy_time import create_busy_time

    specialist = User.objects.create_user(phone="+989121239931")
    membership = SalonMembership.objects.create(
        salon=salon, user=specialist, role=SalonMembership.Role.SPECIALIST
    )
    profile = StaffProfile.objects.create(salon=salon, membership=membership)
    service = Service.objects.create(
        salon=salon, name="خدمت زمان خصوصی", duration_minutes=60, price_toman=1000
    )
    profile.services.add(service)
    start = timezone.localtime(timezone.now() + timedelta(days=30)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    StaffWorkHours.objects.create(
        salon=salon, staff=profile,
        weekday=(start.date().weekday() + 2) % 7,
        start_time=time(8), end_time=time(20),
    )
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری زمان خصوصی", phone="+989121239932"
    )
    block = create_busy_time(
        actor=specialist, start=start, end=start + timedelta(hours=1),
        note="قرار شخصی محرمانه",
    )
    with pytest.raises(SchedulingError, match="تداخل"):
        create_appointment(
            salon=salon, customer=customer, staff=profile,
            service=service, start=start,
        )
    assert block.note == "قرار شخصی محرمانه"
    assert not Appointment.scoped(salon).filter(staff=profile).exists()


@pytest.mark.django_db
def test_reschedule_rejects_other_salon_conflict_without_changing_original(salon, salon_b):
    from apps.appointments.services.scheduling import reschedule_appointment

    specialist = User.objects.create_user(phone="+989121239941")
    base = timezone.localtime(timezone.now() + timedelta(days=32)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    weekday = (base.date().weekday() + 2) % 7
    workplaces = []
    for index, workplace in enumerate((salon, salon_b)):
        membership = SalonMembership.objects.create(
            salon=workplace, user=specialist, role=SalonMembership.Role.SPECIALIST
        )
        profile = StaffProfile.objects.create(salon=workplace, membership=membership)
        service = Service.objects.create(
            salon=workplace, name=f"خدمت جابه‌جایی {index}",
            duration_minutes=60, price_toman=1000,
        )
        profile.services.add(service)
        StaffWorkHours.objects.create(
            salon=workplace, staff=profile, weekday=weekday,
            start_time=time(8), end_time=time(20),
        )
        customer = Customer.objects.create(
            salon=workplace, full_name=f"مشتری جابه‌جایی {index}",
            phone=f"+98912123994{index + 2}",
        )
        workplaces.append((workplace, customer, profile, service))

    first = create_appointment(
        salon=workplaces[0][0], customer=workplaces[0][1],
        staff=workplaces[0][2], service=workplaces[0][3], start=base,
    )
    second = create_appointment(
        salon=workplaces[1][0], customer=workplaces[1][1],
        staff=workplaces[1][2], service=workplaces[1][3],
        start=base + timedelta(hours=2),
    )
    with pytest.raises(SchedulingError, match="تداخل"):
        reschedule_appointment(
            salon=salon_b, appointment_id=second.pk, start=base,
        )
    second.refresh_from_db()
    assert second.start_at == base + timedelta(hours=2)
    with pytest.raises(SchedulingError, match="یافت نشد"):
        reschedule_appointment(
            salon=salon_b, appointment_id=first.pk,
            start=base + timedelta(hours=3),
        )
    moved = reschedule_appointment(
        salon=salon_b, appointment_id=second.pk,
        start=base + timedelta(hours=3),
    )
    assert moved.pk == second.pk
    assert moved.end_at == base + timedelta(hours=4)


@pytest.mark.django_db
def test_reschedule_respects_leave_recorded_at_another_salon(salon, salon_b):
    from apps.appointments.services.scheduling import reschedule_appointment
    from apps.staff.models import StaffTimeOff

    specialist = User.objects.create_user(phone="+989121239921")
    start = timezone.localtime(timezone.now() + timedelta(days=34)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    weekday = (start.date().weekday() + 2) % 7
    profiles = []
    for index, workplace in enumerate((salon, salon_b)):
        membership = SalonMembership.objects.create(
            salon=workplace, user=specialist, role=SalonMembership.Role.SPECIALIST
        )
        profile = StaffProfile.objects.create(salon=workplace, membership=membership)
        service = Service.objects.create(
            salon=workplace, name=f"خدمت مرخصی {index}",
            duration_minutes=60, price_toman=1000,
        )
        profile.services.add(service)
        StaffWorkHours.objects.create(
            salon=workplace, staff=profile, weekday=weekday,
            start_time=time(8), end_time=time(20),
        )
        profiles.append((profile, service))
    customer = Customer.objects.create(
        salon=salon_b, full_name="مشتری مرخصی", phone="+989121239923"
    )
    appointment = create_appointment(
        salon=salon_b, customer=customer, staff=profiles[1][0],
        service=profiles[1][1], start=start,
    )
    StaffTimeOff.objects.create(
        salon=salon, staff=profiles[0][0],
        start_date=start.date(), end_date=start.date(),
        start_time=time(13), end_time=time(15),
    )
    with pytest.raises(SchedulingError, match="مرخصی"):
        reschedule_appointment(
            salon=salon_b, appointment_id=appointment.pk,
            start=start + timedelta(hours=2),
        )
    appointment.refresh_from_db()
    assert appointment.start_at == start


@pytest.mark.django_db
def test_reschedule_rejects_naive_time_and_cancelled_appointment(salon):
    from apps.appointments.services.scheduling import reschedule_appointment

    specialist = User.objects.create_user(phone="+989121239911")
    membership = SalonMembership.objects.create(
        salon=salon, user=specialist, role=SalonMembership.Role.SPECIALIST
    )
    profile = StaffProfile.objects.create(salon=salon, membership=membership)
    service = Service.objects.create(
        salon=salon, name="خدمت وضعیت نوبت",
        duration_minutes=60, price_toman=1000,
    )
    profile.services.add(service)
    start = timezone.localtime(timezone.now() + timedelta(days=36)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    StaffWorkHours.objects.create(
        salon=salon, staff=profile,
        weekday=(start.date().weekday() + 2) % 7,
        start_time=time(8), end_time=time(20),
    )
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری وضعیت نوبت", phone="+989121239912"
    )
    appointment = create_appointment(
        salon=salon, customer=customer, staff=profile,
        service=service, start=start,
    )
    with pytest.raises(SchedulingError, match="منطقه زمانی"):
        reschedule_appointment(
            salon=salon, appointment_id=appointment.pk,
            start=start.replace(tzinfo=None),
        )
    appointment.cancel()
    with pytest.raises(SchedulingError) as error:
        reschedule_appointment(
            salon=salon, appointment_id=appointment.pk,
            start=start + timedelta(hours=1),
        )
    assert "قابل جابه‌جایی نیست" in error.value.messages[0]
    appointment.refresh_from_db()
    assert appointment.start_at == start


@pytest.mark.django_db
def test_reschedule_rejects_service_removed_from_specialist(salon):
    from apps.appointments.services.scheduling import reschedule_appointment

    specialist = User.objects.create_user(phone="+989121239901")
    membership = SalonMembership.objects.create(
        salon=salon, user=specialist, role=SalonMembership.Role.SPECIALIST
    )
    profile = StaffProfile.objects.create(salon=salon, membership=membership)
    service = Service.objects.create(
        salon=salon, name="خدمت حذف‌شده", duration_minutes=60, price_toman=1000
    )
    profile.services.add(service)
    start = timezone.localtime(timezone.now() + timedelta(days=38)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    StaffWorkHours.objects.create(
        salon=salon, staff=profile,
        weekday=(start.date().weekday() + 2) % 7,
        start_time=time(8), end_time=time(20),
    )
    customer = Customer.objects.create(
        salon=salon, full_name="مشتری تغییر خدمت", phone="+989121239902"
    )
    appointment = create_appointment(
        salon=salon, customer=customer, staff=profile,
        service=service, start=start,
    )
    profile.services.remove(service)
    with pytest.raises(SchedulingError) as error:
        reschedule_appointment(
            salon=salon, appointment_id=appointment.pk,
            start=start + timedelta(hours=1),
        )
    assert "ارائه نمی‌دهد" in error.value.messages[0]
    appointment.refresh_from_db()
    assert appointment.start_at == start
