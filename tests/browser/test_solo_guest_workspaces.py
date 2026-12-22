"""Browser release coverage for Solo guest registry and financial sheets."""
from datetime import time, timedelta
from concurrent.futures import ThreadPoolExecutor
from django.db import close_old_connections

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

    def database_check(fn):
        # Playwright sync API owns an active asyncio loop on this thread.
        # Run real ORM assertions on an independent synchronous connection.
        def run():
            close_old_connections()
            try:
                return fn()
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(run).result()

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
            playwright.expect(page.get_by_role("heading", name="متخصصان مهمان", exact=True)).to_be_visible()
            check_width(page)
            for trigger, label in [("افزودن متخصص", "افزودن همکار مهمان"), ("ثبت حضور", "ثبت حضور مهمان")]:
                if trigger == "ثبت حضور":
                    page.get_by_role("button", name="برنامه حضور", exact=True).click()
                original_url = page.url
                page.get_by_role("button", name=trigger, exact=True).click()
                dialog = page.get_by_role("dialog", name=label, exact=True)
                playwright.expect(dialog).to_be_visible()
                playwright.expect(dialog.get_by_role("button", name="ثبت حضور" if trigger == "ثبت حضور" else "ثبت متخصص", exact=True)).to_be_visible()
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
            page.get_by_role("tab", name="دستمزد و اجاره", exact=True).click()
            playwright.expect(page.get_by_role("button", name="ثبت پرداخت", exact=True)).to_be_visible()
            obligation_id = database_check(lambda: GuestVisitObligation.objects.get(visit_id=visit.pk).pk)
            page.get_by_role("button", name="ثبت پرداخت", exact=True).click()
            dialog = page.get_by_role("dialog", name="ثبت تسویه همکاری")
            playwright.expect(dialog).to_be_visible()
            dialog.locator('input[name="amount"]').fill("40000")
            check_width(page)
            dialog.get_by_role("button", name="ثبت تسویه", exact=True).click()
            page.wait_for_load_state("domcontentloaded")
            playwright.expect(page.get_by_role("button", name="ثبت پرداخت", exact=True)).to_be_visible()
            assert database_check(lambda: list(GuestVisitPayment.objects.filter(obligation_id=obligation_id).values_list("amount_toman", flat=True))) == [40000]
            page.get_by_role("button", name="ثبت پرداخت", exact=True).click()
            dialog = page.get_by_role("dialog", name="ثبت تسویه همکاری")
            playwright.expect(dialog.locator('input[name="amount"]')).to_have_value("60000")
            dialog.get_by_role("button", name="انصراف", exact=True).click()
            playwright.expect(dialog).to_be_hidden()
            check_width(page)
        finally:
            browser.close()
