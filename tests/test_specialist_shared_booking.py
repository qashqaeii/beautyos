from datetime import time, timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile, StaffWorkHours
from apps.services.models import Service
from apps.customers.models import Customer
from apps.appointments.models import Appointment

@pytest.mark.django_db
def test_specialist_booking_is_pending_and_shared_with_reception(client, salon, owner_membership):
    user = User.objects.create_user(phone="+989121239881")
    member = SalonMembership.objects.create(salon=salon,user=user,role=SalonMembership.Role.SPECIALIST)
    staff = StaffProfile.objects.create(salon=salon,membership=member,is_bookable=True)
    service = Service.objects.create(salon=salon,name="خدمت تست",duration_minutes=30,price_toman=1000)
    staff.services.add(service)
    customer = Customer.objects.create(salon=salon,full_name="مشتری تست",phone="+989121239882")
    day = timezone.localdate()+timedelta(days=2)
    StaffWorkHours.objects.create(salon=salon,staff=staff,weekday=(day.weekday()+2)%7,start_time=time(8),end_time=time(18))
    client.force_login(user)
    session=client.session
    session["active_salon_id"]=str(salon.pk)
    session.save()
    path=reverse("dashboard:specialist_section",kwargs={"section":"appointments"})
    endpoint=reverse("appointments:create")
    assert client.get(path,{"book":"1"}).context["book_modal_open"]
    assert client.get(reverse("customers:search"),{"q":customer.phone}).json()["results"][0]["id"]==customer.pk
    assert not client.get(reverse("customers:search"),{"q":customer.full_name}).json()["results"]
    assert not client.get(reverse("customers:search"),{"q":"9882"}).json()["results"]
    assert not client.get(reverse("customers:search")).json()["results"]
    payload={"staff":staff.pk,"booking_staff_locked":staff.pk,"customer":customer.pk,
        "customer_search":customer.phone,"service":service.pk,"appointment_date":day.isoformat(),
        "appointment_time":"10:00","status":"pending","booking_return_path":path}
    assert client.post(endpoint,{**payload,"status":"completed"}).status_code==200
    assert not Appointment.scoped(salon).filter(staff=staff).exists()
    response=client.post(endpoint,payload)
    assert response.status_code==302 and response.url==path
    appointment=Appointment.scoped(salon).get(staff=staff)
    assert appointment.status==Appointment.Status.PENDING
    assert client.post(endpoint,payload).status_code==200
    assert Appointment.scoped(salon).filter(staff=staff).count()==1
    assert client.get(reverse("customers:search"),{"q":"9882"}).json()["results"][0]["id"] == customer.pk
    assert client.get(reverse("customers:search")).json()["results"][0]["id"] == customer.pk
    new_payload = {**payload, "customer":"", "customer_search":"", "appointment_time":"11:00", "new_customer_mode":"on", "new_customer_first_name":"مشتری", "new_customer_last_name":"جدید", "new_customer_phone":"09121239885"}
    assert client.post(endpoint,new_payload).status_code == 302
    assert Appointment.scoped(salon).filter(staff=staff,customer__phone="+989121239885",status=Appointment.Status.PENDING).exists()
    assert client.get(reverse("customers:create")).status_code == 403
    for role, phone in [(SalonMembership.Role.MANAGER,"+989121239883"),(SalonMembership.Role.RECEPTIONIST,"+989121239884")]:
        actor=User.objects.create_user(phone=phone)
        SalonMembership.objects.create(salon=salon,user=actor,role=role)
        client.force_login(actor)
        session=client.session
        session["active_salon_id"]=str(salon.pk)
        session.save()
        response=client.get(reverse("reception:desk"),{"day":day.isoformat()})
        assert response.status_code==200
        assert appointment in response.context["queue"]
