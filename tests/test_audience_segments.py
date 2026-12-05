from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.audience_segments import audience_queryset, segment_rules
from apps.platform_admin.models import PlatformActivityEvent


@pytest.mark.django_db
def test_observed_activity_not_assumed_from_salon_status(salon, salon_b):
    now=timezone.now()
    PlatformActivityEvent.objects.create(salon=salon,kind=PlatformActivityEvent.Kind.APPOINTMENT_COMPLETED,
        occurred_at=now-timedelta(days=40))
    rules=segment_rules(now)
    qs=audience_queryset(now)
    assert qs.filter(pk=salon.pk).filter(rules["declining"]).exists()
    assert not qs.filter(pk=salon.pk).filter(rules["no_events"]).exists()
    assert qs.filter(pk=salon_b.pk).filter(rules["no_events"]).exists()
    salon_b.is_active=False
    salon_b.save(update_fields=["is_active"])
    assert not audience_queryset(now).filter(pk=salon_b.pk).exists()


@pytest.mark.django_db
def test_audience_access(client,admin_user,owner_membership):
    url=reverse("platform_admin:audience_segments")
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200


@pytest.mark.django_db
def test_saved_audience_is_dynamic(client,admin_user,salon):
    from apps.platform_admin.models import SavedAudience
    client.force_login(admin_user)
    url=reverse("platform_admin:audience_segments")
    response=client.post(url,{"action":"save","name":"New group","purchase":"no"})
    assert response.status_code==302
    obj=SavedAudience.objects.get(name="New group")
    assert obj.criteria=={"purchase":"no"}
    assert client.get(response.url).status_code==200
    salon.is_active=False
    salon.save(update_fields=["is_active"])
    result=client.get(response.url)
    assert salon.pk not in [item.pk for item in result.context["page"]]
