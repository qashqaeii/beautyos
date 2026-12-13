from datetime import timedelta
import pytest
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.retention.solo_marketing import solo_marketing_summary, segment_customers
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_segments_use_completed_visits_and_exclude_future_bookings(salon, salon_b, owner_membership):
    now=timezone.now()
    staff=StaffProfile.objects.create(salon=salon,membership=owner_membership)
    service=Service.objects.create(salon=salon,name="خدمت")
    def customer(n):
        return Customer.objects.create(salon=salon,full_name=str(n),phone=f"+9891211000{n:02d}")
    def visit(c, days, status):
        start=now+timedelta(days=days)
        return Appointment.objects.create(salon=salon,customer=c,staff=staff,service=service,start_at=start,end_at=start+timedelta(minutes=30),status=status)
    due,dormant,booked,new=[customer(i) for i in range(4)]
    visit(due,-45,Appointment.Status.COMPLETED)
    visit(dormant,-100,Appointment.Status.COMPLETED)
    visit(booked,-100,Appointment.Status.COMPLETED)
    visit(booked,2,Appointment.Status.PENDING)
    visit(new,-40,Appointment.Status.CANCELLED)
    Customer.objects.create(salon=salon_b,full_name="دیگر",phone="+989121100099")
    summary=solo_marketing_summary(salon,now=now)
    assert {k:summary[k] for k in ("total","booked","due","dormant","never_visited")} == {"total":4,"booked":1,"due":1,"dormant":1,"never_visited":1}

    dormant.marketing_consent=True
    dormant.save(update_fields=["marketing_consent"])
    assert list(segment_customers(salon,"dormant",now=now).values_list("pk",flat=True)) == [dormant.pk]
    assert segment_customers(salon,"dormant",consent="yes",now=now).count()==1
    assert segment_customers(salon,"dormant",consent="no",now=now).count()==0
    assert not segment_customers(salon,"invalid",now=now).exists()
