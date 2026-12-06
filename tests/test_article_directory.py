import pytest
from django.urls import reverse
from apps.website.models import BlogPost

@pytest.mark.django_db
def test_article_directory_filters_and_empty(client, admin_user):
    client.force_login(admin_user)
    url = reverse("platform_admin:articles")
    response = client.get(url)
    assert response.status_code == 200
    assert b'class="aw-empty"' in response.content
    BlogPost.objects.create(title="A", body="text", category="one")
    BlogPost.objects.create(title="B", body="text", category="two")
    response = client.get(url, {"category":"one", "sort":"oldest"})
    assert response.context["page"].paginator.count == 1
    assert response.context["page"].object_list[0].title == "A"

@pytest.mark.django_db
def test_article_actions_are_post_only_and_confirmed(client, admin_user):
    client.force_login(admin_user)
    article = BlogPost.objects.create(title="Test", body="text", summary="summary")
    url = reverse("platform_admin:article_action", args=[article.pk])
    assert client.get(url).status_code == 405
    client.post(url, {"action":"delete"})
    assert BlogPost.objects.filter(pk=article.pk).exists()
    client.post(url, {"action":"publish"})
    article.refresh_from_db()
    assert article.status == "published"
    client.post(url, {"action":"duplicate"})
    assert BlogPost.objects.filter(status="draft").count() == 1
    client.post(url, {"action":"draft"})
    article.refresh_from_db()
    assert article.published_at is None
    client.post(url, {"action":"delete","confirmed":"1"})
    assert not BlogPost.objects.filter(pk=article.pk).exists()
