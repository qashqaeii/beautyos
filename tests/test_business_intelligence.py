import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import PlatformActivityEvent
from apps.platform_admin.business_intelligence import product_metrics,cohort_rows,journey_metrics


@pytest.mark.django_db
def test_value_event_counts_unique_salons(salon):
    for _ in range(2):
        PlatformActivityEvent.objects.create(salon=salon,kind="appointment_completed")
    data=product_metrics()
    assert data["north"]==1
    assert data["observed"]==1
    assert next(row for row in data["rows"] if row["label"]=="تکمیل نوبت")["volume"]==2


@pytest.mark.django_db
def test_empty_mature_cohort():
    assert len(cohort_rows())==12
    assert journey_metrics()[0]["count"]==0


@pytest.mark.django_db
@pytest.mark.parametrize("route",["bi_dashboard","bi_cohorts","bi_journey","bi_quality","bi_roadmap","bi_export"])
def test_access(client,admin_user,owner_membership,route):
    url=reverse("platform_admin:"+route)
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200
