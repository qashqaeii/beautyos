import pytest
from django.test import RequestFactory
from django.urls import reverse
from apps.platform_admin.models import ReferralCode, ReferralRegistration
from apps.platform_admin.referrals import capture_referral_touch, capture_referral_registration, KEY


@pytest.mark.django_db
def test_referral_unique_and_no_self_referral(salon, salon_b, user):
    code=ReferralCode.objects.create(salon=salon,code="test-ref",reward_toman=100)
    request=RequestFactory().get("/", {"ref":code.code})
    request.session={}
    capture_referral_touch(request)
    assert KEY in request.session
    assert capture_referral_registration(request=request,salon=salon,user=user) is None
    record=capture_referral_registration(request=request,salon=salon_b,user=user)
    assert record is not None
    assert capture_referral_registration(request=request,salon=salon_b,user=user).pk==record.pk
    assert ReferralRegistration.objects.count()==1


@pytest.mark.django_db
def test_referral_access_and_unpaid_review(client,admin_user,owner_membership,salon,salon_b):
    code=ReferralCode.objects.create(salon=salon,code="test-ref")
    from django.utils import timezone
    row=ReferralRegistration.objects.create(code=code,salon=salon_b,touched_at=timezone.now())
    url=reverse("platform_admin:referral_review",args=[row.pk])
    client.force_login(owner_membership.user)
    assert client.post(url,{"decision":"approved","note":"test review"}).status_code==403
    client.force_login(admin_user)
    assert client.post(url,{"decision":"approved","note":"test review"}).status_code==400
    assert client.get(reverse("platform_admin:referrals")).status_code==200


@pytest.mark.django_db
def test_referral_directory_tabs(client, admin_user, salon):
    ReferralCode.objects.create(salon=salon,code="directory-test")
    client.force_login(admin_user)
    url=reverse("platform_admin:referrals")
    response=client.get(url,{"tab":"codes","layout":"grid","q":"directory-test"})
    assert response.status_code==200
    assert response.context["codes"].paginator.count==1
    assert response.context["summary"]["rate"] is None
    assert client.get(url,{"tab":"rewards"}).status_code==200
