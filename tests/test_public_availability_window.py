from datetime import datetime, time, timedelta
import pytest
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.appointments.services.public_availability import availability_window, public_slots
from apps.customers.models import Customer
from apps.services.models import Service, ServiceCategory
from apps.staff.models import StaffProfile, StaffWorkHours, StaffTimeOff


@pytest.mark.django_db
def test_full_duration_busy_and_leave_are_excluded(salon, owner_membership):
    category=ServiceCategory.objects.create(salon=salon,name="تست")
    service=Service.objects.create(salon=salon,category=category,name="خدمت",duration_minutes=60,price_toman=100000,is_public=True)
    staff=StaffProfile.objects.create(salon=salon,membership=owner_membership)
    staff.services.add(service)
    day=timezone.localdate()+timedelta(days=2)
    for d in (day,day+timedelta(days=1)):
        StaffWorkHours.objects.create(salon=salon,staff=staff,weekday=(d.weekday()+2)%7,start_time=time(9),end_time=time(12))
    customer=Customer.objects.create(salon=salon,full_name="مشتری",phone="+989121110099")
    start=timezone.make_aware(datetime.combine(day,time(10)))
    Appointment.objects.create(salon=salon,staff=staff,customer=customer,service=service,start_at=start,end_at=start+timedelta(hours=1),status="confirmed")
    slots=public_slots(salon,staff,service,day)
    assert [timezone.localtime(s).time() for s in slots]==[time(9),time(11)]
    StaffTimeOff.objects.create(salon=salon,staff=staff,start_date=day,end_date=day)
    window=availability_window(salon,staff,service,day)
    assert not window["slots"]
    assert not window["days"][0]["available"]
    assert window["days"][1]["available"]
    assert timezone.localtime(window["nearest"]).date()==day+timedelta(days=1)
