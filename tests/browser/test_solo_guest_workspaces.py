"""Browser release coverage for Solo guest registry and financial sheets."""
from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.services.models import Service
from apps.staff.models import GuestProvider, GuestVisit, GuestVisitObligation, GuestVisitPayment


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(390, 844), (768, 1024), (1440, 900)])
def test_guest_registry_and_finance_sheets(live_server, client, settings, salon, owner_membership, width, height):
    playwright = pytest.importorskip("playwright.sync_api")
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-browser-guest", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active",
        starts_at=now, ends_at=now+timedelta(days=30))
    service = Service.objects.create(salon=salon, name="مانیکور", duration_minutes=30, price_toman=500000)
    guest = GuestProvider.objects.create(salon=salon, name="همکار آزمایشی")
    guest.services.add(service)
    visit = GuestVisit.objects.create(salon=salon, guest=guest, day=timezone.localdate()-timedelta(days=1),
        start_time=time(10), end_time=time(12), mode="fixed", amount=100000)
    client.force_login(owner_membership.user)

    def check_width(page):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), page.url

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={"width": width, "height": height}, locale="fa-IR")
            context.add_cookies([{"name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": live_server.url}])
            page = context.new_page()
            page.goto(live_server.url + reverse("staff:guests"))
            playwright.expect(page.get_by_role("heading", name="همکاران مهمان", exact=True)).to_be_visible()
            check_width(page)
            for trigger, label in [("افزودن همکار مهمان", "افزودن همکار مهمان"), ("ثبت حضور", "ثبت حضور مهمان")]:
                original_url = page.url
                page.get_by_role("button", name=trigger, exact=True).click()
                dialog = page.get_by_role("dialog", name=label, exact=True)
                playwright.expect(dialog).to_be_visible()
                playwright.expect(dialog.get_by_role("button", name="ثبت", exact=True)).to_be_visible()
                check_width(page)
                dialog.get_by_role("button", name="انصراف", exact=True).click()
                playwright.expect(dialog).to_be_hidden()
                assert page.url == original_url

            page.get_by_role("link", name="تسویه همکاری").click()
            playwright.expect(page.get_by_role("heading", name="مالی همکاران مهمان")).to_be_visible()
            check_width(page)
            page.get_by_role("button", name="تأیید تعهد", exact=True).click()
            dialog = page.get_by_role("dialog", name="تأیید تعهد همکاری")
            playwright.expect(dialog).to_be_visible()
            dialog.get_by_role("button", name="تأیید و ثبت تعهد").click()
            page.wait_for_load_state("domcontentloaded")
            playwright.expect(page.get_by_role("button", name="ثبت پرداخت", exact=True)).to_be_visible()
            obligation = GuestVisitObligation.objects.get(visit=visit)
            page.get_by_role("button", name="ثبت پرداخت", exact=True).click()
            dialog = page.get_by_role("dialog", name="ثبت تسویه همکاری")
            playwright.expect(dialog).to_be_visible()
            dialog.locator('input[name="amount"]').fill("40000")
            check_width(page)
            dialog.get_by_role("button", name="ثبت تسویه", exact=True).click()
            page.wait_for_load_state("domcontentloaded")
            playwright.expect(page.get_by_role("button", name="ثبت پرداخت", exact=True)).to_be_visible()
            assert list(GuestVisitPayment.objects.filter(obligation=obligation).values_list("amount_toman", flat=True)) == [40000]
            page.get_by_role("button", name="ثبت پرداخت", exact=True).click()
            dialog = page.get_by_role("dialog", name="ثبت تسویه همکاری")
            playwright.expect(dialog.locator('input[name="amount"]')).to_have_value("60000")
            dialog.get_by_role("button", name="انصراف", exact=True).click()
            playwright.expect(dialog).to_be_hidden()
            check_width(page)
        finally:
            browser.close()
