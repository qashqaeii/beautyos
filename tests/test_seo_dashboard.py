import pytest
from datetime import timedelta
from django.utils import timezone
from django.urls import reverse
from apps.platform_admin.models import SEOReportRow, SEOSearchQuery
from apps.platform_admin.google_reporting import TOTAL,EVIDENCE

@pytest.mark.django_db
def test_dashboard_totals_and_queries(client, admin_user, settings):
    settings.BEAUTYOS_GSC_PROPERTY="sc-domain:example.com"
    settings.BEAUTYOS_SEO_ORIGIN=""
    client.force_login(admin_user)
    day=timezone.localdate()-timedelta(days=3)
    for path, clicks in [(TOTAL,10),("/a",9)]:
        SEOReportRow.objects.create(source="gsc",property_key=settings.BEAUTYOS_GSC_PROPERTY,day=day,path=path,visits=clicks,impressions=100,position=5,evidence=EVIDENCE)
    SEOSearchQuery.objects.create(property_key=settings.BEAUTYOS_GSC_PROPERTY,day=day,phrase="beauty",clicks=2,impressions=120,position=8)
    response=client.get(reverse("platform_admin:seo_dashboard"),{"days":"7"})
    assert response.status_code==200
    assert response.context["cards"][0][1]==10
    assert response.context["cards"][2][1]==10
    assert response.context["coverage"]==1
    assert not response.context["comparable"]
    assert response.context["pages"][0]["label"]=="/a"
    assert response.context["opportunities"][0]["label"]=="beauty"
