from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(390,844),(768,1024),(1440,900)])
def test_solo_insights_responsive(live_server, client, settings, salon, owner_membership, width, height):
    playwright = pytest.importorskip("playwright.sync_api")
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-insights-browser",name="Solo",product_tier="solo")
    SalonSubscription.objects.update_or_create(salon=salon,defaults={
        "plan":plan,"status":"active","starts_at":now,"ends_at":now+timedelta(days=30)})
    client.force_login(owner_membership.user)
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={"width":width,"height":height},locale="fa-IR")
            context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":live_server.url}])
            page = context.new_page()
            page_errors = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            url = live_server.url + reverse("dashboard:solo_insights")
            response = page.goto(url)
            assert response.status == 200
            playwright.expect(page.get_by_role("heading",name="تحلیل کسب‌وکار",exact=True)).to_be_visible()
            playwright.expect(page.get_by_role("heading",name="مشاور کسب‌وکار",exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
            playwright.expect(page.get_by_text("هنوز سابقه کافی برای تحلیل وفاداری ندارید", exact=True)).to_be_visible()
            assert page.locator(".solo-insights progress").count() == 0
            page.get_by_role("link",name="۷ روز اخیر",exact=True).click()
            playwright.expect(page.get_by_role("link",name="۷ روز اخیر",exact=True)).to_have_attribute("aria-current","page")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
            assert not page_errors
        finally:
            browser.close()
