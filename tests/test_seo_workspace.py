import pytest
from django.urls import reverse
from apps.website.models import BlogPost
from apps.platform_admin.seo_workspace import audit_queryset, ISSUES


@pytest.mark.django_db
def test_audit_only_public_articles():
    BlogPost.objects.create(title="Draft",body="text")
    post=BlogPost.objects.create(title="Public",body="text",status="published")
    assert list(audit_queryset().filter(ISSUES["summary"][1]).values_list("pk",flat=True))==[post.pk]


@pytest.mark.django_db
@pytest.mark.parametrize("route",["seo_dashboard","seo_plans","seo_keywords","seo_audit"])
def test_seo_access(client,admin_user,owner_membership,route):
    url=reverse("platform_admin:"+route)
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200
