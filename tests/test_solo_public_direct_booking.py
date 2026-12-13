from datetime import timedelta, time
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonMembership
from apps.services.models import Service, ServiceCategory
from apps.staff.models import StaffProfile, StaffWorkHours, GuestProvider
from apps.appointments.public_booking import public_booking_staff


@pytest.mark.django_db
def test_solo_service_selects_owner_and_ignores_forged_staff(client, salon, owner_membership):
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="solo-direct-test",name="Solo",product_tier="solo")
    SalonSubscription.objects.create(salon=salon,plan=plan,status="active",starts_at=now,ends_at=now+timedelta(days=30))
    category=ServiceCategory.objects.create(salon=salon,name="خدمات")
    service=Service.objects.create(salon=salon,category=category,name="مانیکور",duration_minutes=30,price_toman=200000,is_public=True)
    other=Service.objects.create(salon=salon,category=category,name="خدمت دیگر",duration_minutes=30,price_toman=200000,is_public=True)
    owner=StaffProfile.objects.create(salon=salon,membership=owner_membership)
    owner.services.add(service)
    user=User.objects.create_user(phone="+989121000199",full_name="متخصص")
    member=SalonMembership.objects.create(salon=salon,user=user,role=SalonMembership.Role.SPECIALIST)
    staff=StaffProfile.objects.create(salon=salon,membership=member)
    staff.services.add(service,other)
    guest=GuestProvider.objects.create(salon=salon,name="مهمان")
    guest_profile=StaffProfile.objects.create(salon=salon,guest=guest,is_bookable=True)
    guest_profile.services.add(service)
    assert list(public_booking_staff(salon)) == [owner]
    kw={"slug":salon.slug}
    response=client.get(reverse("salons_public:booking_start",kwargs=kw))
    assert list(response.context["services"]) == [service]
    response=client.get(reverse("salons_public:booking_staff",kwargs=kw),{"service":service.pk})
    assert response.url==reverse("salons_public:booking_datetime",kwargs=kw)
    assert client.session["booking"]["staff_id"]==owner.pk
    response=client.get(response.url,{"staff":staff.pk})
    assert response.status_code==200
    assert response.context["staff"]==owner
    assert response.context["solo_public"]
    assert client.get(reverse("salons_public:booking_staff",kwargs=kw),{"service":other.pk}).status_code==302
