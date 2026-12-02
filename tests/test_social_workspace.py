import pytest
from django.urls import reverse
from apps.platform_admin.models import SocialAccount,SocialPostPlan
from apps.platform_admin.social_workspace import PostForm
from apps.core.utils.dates import to_jalali
from django.utils import timezone


@pytest.mark.django_db
def test_publication_requires_evidence():
    account=SocialAccount.objects.create(network="instagram",handle="beautyos")
    data={"account":account.pk,"title":"test","format":"post","scheduled_on":to_jalali(timezone.localdate()),"status":"published"}
    assert not PostForm(data).is_valid()
    data["published_url"]="https://www.instagram.com/p/example/"
    assert PostForm(data).is_valid()


@pytest.mark.django_db
@pytest.mark.parametrize("section",["accounts","ideas","calendar","engagement","partners"])
def test_social_access(client,admin_user,owner_membership,section):
    url=reverse("platform_admin:social_desk",args=[section])
    assert client.get(url).status_code==302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    assert client.get(url).status_code==200


@pytest.mark.django_db
def test_dashboard(client,admin_user):
    client.force_login(admin_user)
    assert client.get(reverse("platform_admin:social_dashboard")).status_code==200
