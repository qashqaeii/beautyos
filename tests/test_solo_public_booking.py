from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.public_booking import public_booking_profiles, validate_public_booking_prerequisites
from apps.appointments.services.scheduling import SchedulingError
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonMembership, SalonWorkHours
from apps.services.models import Service
from apps.staff.models import StaffProfile, StaffWorkHours
from apps.dashboard.role_services import day_bounds


@pytest.mark.django_db
def test_solo_public_booking_flow(client, salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-booking-test", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active",
        starts_at=now-timedelta(days=1), ends_at=now+timedelta(days=30))
    owner, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership,
        defaults={"display_name":"مالک", "is_active":True, "is_bookable":True})
    owner.is_active = owner.is_bookable = True
    owner.save(update_fields=["is_active","is_bookable"])
    service = Service.objects.create(salon=salon, name="خدمت مالک", duration_minutes=60, price_toman=100000)
    hidden = Service.objects.create(salon=salon, name="خدمت خصوصی", is_public=False)
    other_service = Service.objects.create(salon=salon, name="خدمت غیرقابل ارائه")
    owner.services.add(service, hidden)
    other_user = User.objects.create_user(phone="+989121115536", full_name="متخصص قبلی")
    other_member = SalonMembership.objects.create(salon=salon, user=other_user, role=SalonMembership.Role.SPECIALIST)
    other, _ = StaffProfile.objects.get_or_create(salon=salon, membership=other_member,
        defaults={"display_name":"متخصص قبلی"})
    other.services.add(service, other_service)
    tomorrow = timezone.localdate()+timedelta(days=1)
    weekday = (tomorrow.weekday()+2)%7
    StaffWorkHours.objects.update_or_create(salon=salon, staff=owner, weekday=weekday,
        defaults={"start_time":time(10), "end_time":time(12), "is_closed":False})
    SalonWorkHours.objects.update_or_create(salon=salon, weekday=weekday,
        defaults={"start_time":time(10), "end_time":time(12), "is_closed":False})
    salon.is_accepting_bookings = True
    salon.save(update_fields=["is_accepting_bookings"])
    def url(name):
        return reverse("salons_public:"+name, kwargs={"slug":salon.slug})
    assert list(public_booking_profiles(salon).values_list("pk",flat=True)) == [owner.pk]
    response = client.get(url("booking_start"))
    assert response.status_code == 200
    assert list(response.context["services"]) == [service]
    response = client.get(url("booking_staff"), {"service":service.pk})
    assert response.status_code == 302 and response.url == url("booking_datetime")
    assert client.session["booking"]["staff_id"] == owner.pk
    response = client.get(url("booking_datetime"), {"day":tomorrow.isoformat()})
    assert response.status_code == 200
    assert response.context["slots"]
    assert "no-store" in response["Cache-Control"]
    assert client.get(url("booking_datetime"), {"staff":other.pk}).status_code == 404
    assert client.get(url("booking_pick_slot")).status_code == 405
    start, _ = day_bounds(tomorrow)
    with pytest.raises(SchedulingError):
        validate_public_booking_prerequisites(salon=salon, staff=other, service=service, start=start+timedelta(hours=10))
    salon.is_accepting_bookings = False
    salon.save(update_fields=["is_accepting_bookings"])
    paused = client.get(url("booking_start"))
    assert paused.status_code == 200
    assert "public/booking/booking_unavailable.html" in [t.name for t in paused.templates]
    assert "no-store" in paused["Cache-Control"]
    assert client.get(url("booking_staff"), {"service": service.pk}).status_code == 404
    assert client.get(url("booking_datetime")).status_code == 404
    assert client.post(url("booking_pick_slot"), {"start_iso": (start+timedelta(hours=10)).isoformat()}).status_code == 404
    with pytest.raises(SchedulingError):
        validate_public_booking_prerequisites(salon=salon, staff=owner, service=service, start=start+timedelta(hours=10))


@pytest.mark.django_db(transaction=True)
def test_concurrent_public_booking_one_slot(salon, owner_membership):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import connection, connections, close_old_connections
    from apps.appointments.models import Appointment
    from apps.appointments.services.scheduling import create_appointment
    from apps.customers.models import Customer

    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    owner, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership,
        defaults={"display_name":"مالک"})
    owner.is_active = owner.is_bookable = True
    owner.save(update_fields=["is_active", "is_bookable"])
    service = Service.objects.create(salon=salon, name="رزرو همزمان", duration_minutes=60, price_toman=100000)
    owner.services.add(service)
    customers = [Customer.objects.create(salon=salon, full_name=f"مشتری {i}", phone=f"+98912111554{i}") for i in (1,2)]
    tomorrow = timezone.localdate()+timedelta(days=1)
    weekday = (tomorrow.weekday()+2)%7
    StaffWorkHours.objects.update_or_create(salon=salon, staff=owner, weekday=weekday,
        defaults={"start_time":time(10),"end_time":time(12),"is_closed":False})
    SalonWorkHours.objects.update_or_create(salon=salon, weekday=weekday,
        defaults={"start_time":time(10),"end_time":time(12),"is_closed":False})
    salon.is_accepting_bookings = True
    salon.save(update_fields=["is_accepting_bookings"])
    start, _ = day_bounds(tomorrow)
    start += timedelta(hours=10)
    barrier = Barrier(2)

    def worker(customer):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            appointment = create_appointment(salon=salon, customer=customer, staff=owner,
                service=service, start=start, source=Appointment.Source.PUBLIC,
                status=Appointment.Status.PENDING)
            return ("ok", appointment.pk)
        except SchedulingError:
            return ("rejected", None)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(worker, customers))
    assert sorted(result[0] for result in results) == ["ok", "rejected"]
    assert Appointment.scoped(salon).filter(staff=owner, start_at=start).count() == 1
