import pytest
from django.urls import reverse
from apps.website.models import BlogPost

@pytest.mark.django_db
def test_article_studio_draft_intent(client, admin_user):
    client.force_login(admin_user)
    url=reverse("platform_admin:article_new")
    assert client.get(url).status_code==200
    response=client.post(url,{"title":"Studio draft","slug":"studio-draft","body":"Text","summary":"Summary","status":"published","intent":"draft"})
    assert response.status_code==302
    assert BlogPost.objects.get(slug="studio-draft").status=="draft"

@pytest.mark.django_db
def test_article_studio_publish_intent(client, admin_user):
    client.force_login(admin_user)
    response=client.post(reverse("platform_admin:article_new"),{"title":"Studio article","slug":"studio-article","body":"Text","summary":"Summary","status":"draft","intent":"publish"})
    assert response.status_code==302
    assert BlogPost.objects.get(slug="studio-article").published_at is not None
