from datetime import timedelta
import pytest
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.retention.campaigns import eligible_members
from apps.retention.campaign_preview import sms_parts, estimate_snapshot
from apps.services.models import Service
from apps.staff.models import StaffProfile


def test_unicode_estimate(settings):
    settings.BEAUTYOS_SMS_ESTIMATE_TOMAN_PER_PART=100
    assert sms_parts("آ"*70)==1
    assert sms_parts("آ"*71)==2
    assert sms_parts("😀"*36)==2
    assert estimate_snapshot(["آ"*70,"آ"*71])["cost"]==300
    settings.BEAUTYOS_SMS_ESTIMATE_TOMAN_PER_PART=None
    assert estimate_snapshot(["آ"])["cost"] is None


@pytest.mark.django_db
def test_solo_campaign_matches_dormant_segment_and_excludes_booked(salon,owner_membership):
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="solo-campaign-test",name="Solo",product_tier="solo")
    SalonSubscription.objects.create(salon=salon,plan=plan,status="active",starts_at=now,ends_at=now+timedelta(days=30))
    staff=StaffProfile.objects.create(salon=salon,membership=owner_membership)
    service=Service.objects.create(salon=salon,name="خدمت")
    def make(i, consent):
        c=Customer.objects.create(salon=salon,full_name=str(i),phone=f"+9891211888{i:02d}",marketing_consent=consent)
        start=now-timedelta(days=100)
        Appointment.objects.create(salon=salon,staff=staff,service=service,customer=c,start_at=start,end_at=start+timedelta(minutes=30),status=Appointment.Status.COMPLETED)
        return c
    eligible=make(1,True)
    make(2,False)
    booked=make(3,True)
    start=now+timedelta(days=2)
    Appointment.objects.create(salon=salon,staff=staff,service=service,customer=booked,start_at=start,end_at=start+timedelta(minutes=30),status=Appointment.Status.PENDING)
    assert list(eligible_members(salon,"inactive").values_list("pk",flat=True))==[eligible.pk]
