from datetime import timedelta, time
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonSettings
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_solo_onboarding_requires_owner_provider_and_hours(client, salon, owner_membership):
    settings, _ = SalonSettings.objects.get_or_create(salon=salon)
    settings.onboarding_completed_at = None
    settings.save()
    plan = SubscriptionPlan.objects.create(code="solo-onboarding-test", name="Solo", product_tier="solo")
    now = timezone.now()
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    service = Service.objects.create(salon=salon, name="مانیکور", duration_minutes=30, price_toman=100000)
    client.force_login(owner_membership.user)
    session=client.session
    session["active_salon_id"]=str(salon.pk)
    session.save()
    step4=reverse("salons_onboarding:wizard", kwargs={"step":4})
    assert client.get(step4).context["solo_setup"]
    assert client.post(step4, {"action":"skip"}).status_code == 200
    response=client.post(step4, {"display_name":"متخصص مستقل","title":"ناخن","services":[service.pk]})
    assert response.status_code == 302
    profile=StaffProfile.scoped(salon).get(membership=owner_membership)
    assert profile.is_bookable and profile.services.filter(pk=service.pk).exists()
    step5=reverse("salons_onboarding:wizard", kwargs={"step":5})
    step6=reverse("salons_onboarding:wizard", kwargs={"step":6})
    assert client.post(step5, {"action":"skip"}).status_code == 302
    assert profile.work_hours.filter(is_closed=False, start_time=time(9)).exists()
    assert client.post(step6).status_code == 302
    settings.refresh_from_db()
    assert settings.onboarding_completed_at is not None
