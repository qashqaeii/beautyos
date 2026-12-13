from datetime import timedelta
import pytest
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.retention.revisit import revisit_recommendations
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_revisit_uses_service_cycle_then_history_and_suppresses_future(salon, owner_membership):
    now = timezone.now()
    staff = StaffProfile.objects.create(salon=salon, membership=owner_membership)
    service = Service.objects.create(salon=salon,name="ترمیم",revisit_days=21)
    history = Service.objects.create(salon=salon,name="مانیکور")
    a,b,c = [Customer.objects.create(salon=salon,full_name=str(i),phone=f"+9891211330{i:02d}") for i in range(3)]
    def visit(customer, service, days, status=Appointment.Status.COMPLETED):
        start=now+timedelta(days=days)
        Appointment.objects.create(salon=salon,customer=customer,staff=staff,service=service,
            start_at=start,end_at=start+timedelta(minutes=30),status=status)
    visit(a,service,-30)
    for days in (-70,-50,-30):
        visit(b,history,days)
    visit(c,service,-30)
    visit(c,service,1,Appointment.Status.PENDING)
    result=revisit_recommendations(salon,[a,b,c],now=now)
    assert result[a.pk]["cadence"]==21 and result[a.pk]["overdue_days"]==9
    assert result[b.pk]["basis"]=="history" and result[b.pk]["cadence"]==20
    assert c.pk not in result
    service.is_active=False
    service.save(update_fields=["is_active"])
    assert a.pk not in revisit_recommendations(salon,[a],now=now)
