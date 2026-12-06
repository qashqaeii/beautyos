import pytest
from datetime import date
from django.urls import reverse
from apps.platform_admin.models import EditorialPlan
from apps.core.utils.dates import to_jalali

@pytest.mark.django_db
def test_calendar_month_and_modal(client, admin_user):
    client.force_login(admin_user)
    url = reverse("platform_admin:seo_plans")
    response = client.get(url, {"month":"1405-09"})
    assert response.status_code == 200
    cells = response.context["cells"]
    assert len(cells) in (28,35,42)
    assert cells[0]["day"].weekday() == 5
    assert not response.context["show_form"]
    response = client.get(url, {"month":"1405-09","day":"1405/09/15","new":"1"})
    assert response.context["show_form"]
    assert to_jalali(response.context["form"].initial["scheduled_on"]) == "1405/09/15"
    response = client.post(url, {"title":"Plan","scheduled_on":"1405/09/15","status":"idea"})
    assert response.status_code == 302
    assert to_jalali(EditorialPlan.objects.get().scheduled_on) == "1405/09/15"

@pytest.mark.django_db
def test_calendar_views(client, admin_user):
    client.force_login(admin_user)
    url=reverse("platform_admin:seo_plans")
    for layout in ("month","week","list","board"):
        response=client.get(url,{"view":layout})
        assert response.status_code==200
        assert response.context["layout"]==layout
