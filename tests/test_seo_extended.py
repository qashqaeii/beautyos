import pytest
from django.urls import reverse
from apps.platform_admin.models import ContentLanding
from apps.website.sitemaps import PublishedLandingSitemap


@pytest.mark.django_db
def test_landing_publication(client):
    page=ContentLanding.objects.create(title="Test",slug="test",description="Test description",body="<script>alert(1)</script>")
    url=reverse("website:content_landing",args=[page.slug])
    assert client.get(url).status_code==404
    assert not PublishedLandingSitemap().items().exists()
    page.is_published=True
    page.save()
    result=client.get(url)
    assert result.status_code==200
    assert b"<script>alert(1)</script>" not in result.content
    assert PublishedLandingSitemap().items().filter(pk=page.pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("route,args",[("seo_landings",[]),("seo_competitors",[]),("seo_metrics",["gsc"]),("seo_metrics",["ga4"]),("seo_conversions",[]),("seo_technical",[])])
def test_admin_only(client,admin_user,owner_membership,route,args):
    url=reverse("platform_admin:"+route,args=args)
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200
