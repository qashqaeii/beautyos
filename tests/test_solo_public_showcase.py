from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.portfolio.models import PortfolioItem
from apps.services.models import Service
from apps.staff.models import StaffProfile, StaffWorkHours
from datetime import time


@pytest.mark.django_db
def test_public_showcase_filters_private_work_and_links_bookable_service(client, salon, salon_b, owner_membership):
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="solo-showcase",name="Solo",product_tier="solo")
    SalonSubscription.objects.create(salon=salon,plan=plan,status="active",starts_at=now,ends_at=now+timedelta(days=30))
    public=Service.objects.create(salon=salon,name="مانیکور",is_public=True)
    private=Service.objects.create(salon=salon,name="خدمت خصوصی",is_public=False)
    foreign=Service.objects.create(salon=salon_b,name="خدمت دیگر")
    profile=StaffProfile.objects.create(salon=salon,membership=owner_membership,display_name="متخصص",bio="معرفی تخصص")
    profile.services.add(public,private)
    StaffWorkHours.objects.create(salon=salon,staff=profile,weekday=0,start_time=time(9),end_time=time(17))
    work=PortfolioItem.objects.create(salon=salon,title="نمونه عمومی",image="portfolio/test.webp",service=public)
    PortfolioItem.objects.create(salon=salon,title="نمونه خصوصی",image="portfolio/private.webp",service=private)
    PortfolioItem.objects.create(salon=salon,title="نمونه پیش‌نویس",image="portfolio/draft.webp",is_published=False)
    PortfolioItem.objects.create(salon=salon,title="نمونه ناسازگار",image="portfolio/foreign.webp",service=foreign)
    response=client.get(reverse("salons_public:landing",kwargs={"slug":salon.slug}))
    assert response.status_code==200
    assert [s.pk for s in response.context["services"]]==[public.pk]
    assert [i.pk for i in response.context["portfolio"]]==[work.pk]
    assert response.context["portfolio"][0].public_can_book
    assert reverse("salons_public:booking_staff",kwargs={"slug":salon.slug})+f"?service={public.pk}" in response.content.decode()
