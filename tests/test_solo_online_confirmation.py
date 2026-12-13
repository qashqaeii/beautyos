from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.appointments.services.confirmation import confirm_pending_appointment, AppointmentConfirmError
from apps.customers.models import Customer
from apps.retention.models import AutomationPolicy, AutomationMessage
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_pending_online_confirmation_enqueues_once(salon, owner_membership):
    customer=Customer.objects.create(salon=salon,full_name="مشتری",phone="+989121010101")
    staff=StaffProfile.objects.create(salon=salon,membership=owner_membership)
    service=Service.objects.create(salon=salon,name="خدمت")
    start=timezone.now()+timedelta(days=1)
    appt=Appointment.objects.create(salon=salon,customer=customer,staff=staff,service=service,
        start_at=start,end_at=start+timedelta(minutes=30),source=Appointment.Source.PUBLIC,status=Appointment.Status.PENDING)
    AutomationPolicy.objects.create(salon=salon,confirmation_enabled=True)
    assert not AutomationMessage.scoped(salon).filter(appointment=appt).exists()
    assert confirm_pending_appointment(salon=salon,appointment_id=appt.pk)[1]
    assert not confirm_pending_appointment(salon=salon,appointment_id=appt.pk)[1]
    assert AutomationMessage.scoped(salon).filter(appointment=appt,kind="confirmation").count()==1


@pytest.mark.django_db
def test_expired_public_request_cannot_be_confirmed(salon, owner_membership):
    customer=Customer.objects.create(salon=salon,full_name="مشتری",phone="+989121010102")
    staff=StaffProfile.objects.create(salon=salon,membership=owner_membership)
    service=Service.objects.create(salon=salon,name="خدمت")
    start=timezone.now()-timedelta(days=1)
    appt=Appointment.objects.create(salon=salon,customer=customer,staff=staff,service=service,
        start_at=start,end_at=start+timedelta(minutes=30),source=Appointment.Source.PUBLIC,status=Appointment.Status.PENDING)
    with pytest.raises(AppointmentConfirmError):
        confirm_pending_appointment(salon=salon,appointment_id=appt.pk)
    appt.refresh_from_db()
    assert appt.status==Appointment.Status.PENDING
