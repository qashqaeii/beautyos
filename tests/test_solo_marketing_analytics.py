from datetime import timedelta
import pytest
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.retention.solo_analytics import marketing_analytics
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_period_returning_customers_and_empty_denominators(salon, owner_membership):
    now=timezone.now()
    empty=marketing_analytics(salon,now=now)
    assert empty["return_rate"] is None and empty["delivery_rate"] is None
    staff=StaffProfile.objects.create(salon=salon,membership=owner_membership)
    service=Service.objects.create(salon=salon,name="خدمت")
    a,b=[Customer.objects.create(salon=salon,full_name=str(i),phone=f"+9891211555{i:02d}") for i in range(2)]
    def visit(c,days,status=Appointment.Status.COMPLETED):
        start=now-timedelta(days=days)
        Appointment.objects.create(salon=salon,customer=c,staff=staff,service=service,start_at=start,end_at=start+timedelta(minutes=30),status=status)
    visit(a,40)
    visit(a,10)
    visit(a,5)
    visit(b,4)
    visit(b,50,Appointment.Status.CANCELLED)
    data=marketing_analytics(salon,now=now)
    assert data["visited"]==2 and data["returning"]==1
    assert data["return_rate"]==50 and data["new"]==1
    assert "loyalty" not in data
