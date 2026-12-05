import pytest
from apps.platform_admin.department_views import UTMForm
from apps.platform_admin.models import TrackingLink
from django.urls import reverse

@pytest.mark.django_db
def test_utm_preserves_query_fragment_and_replaces_tags():
    form=UTMForm({"url":"https://example.com/?a=1&UTM_SOURCE=old#section","source":"instagram","medium":"paid_social","campaign":"winter"})
    assert form.is_valid(), form.errors
    assert form.build()=="https://example.com/?a=1&utm_source=instagram&utm_medium=paid_social&utm_campaign=winter#section"

@pytest.mark.django_db
def test_utm_library_deduplicates(client, admin_user):
    client.force_login(admin_user)
    url=reverse("platform_admin:utm_builder")
    data={"url":"https://example.com/","source":"instagram","medium":"paid_social","campaign":"winter","action":"save"}
    assert client.post(url,data).status_code==302
    assert client.post(url,data).status_code==302
    assert TrackingLink.objects.count()==1
