import pytest
from apps.platform_admin.technical_seo import PageParser, origin
from django.urls import reverse

def test_parser():
    p = PageParser()
    p.feed('<title>Title</title><h1>One</h1><img src="a"><img alt=""><script type="application/ld+json">{bad}</script>')
    assert p.title == "Title"
    assert p.h1 == 1
    assert p.missing_alt == 1
    assert p.bad_json == 1

def test_origin(settings):
    settings.BEAUTYOS_SEO_ORIGIN = "https://example.com/control/"
    with pytest.raises(ValueError):
        origin()

@pytest.mark.django_db
def test_empty_technical_dashboard(client, admin_user, settings):
    settings.BEAUTYOS_SEO_ORIGIN = ""
    client.force_login(admin_user)
    response = client.get(reverse("platform_admin:seo_technical"))
    assert response.status_code == 200
    assert response.context["scan"] is None
    assert all(row[1] is None for row in response.context["kpis"])
