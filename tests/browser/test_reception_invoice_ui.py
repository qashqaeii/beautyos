"""Chromium E2E for receptionist invoice creation and printable copy (mobile/desktop)."""
from urllib.parse import urlsplit

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from apps.appointments.services.confirmation import confirm_pending_appointment
from apps.appointments.services.lifecycle import complete_appointment
from tests.test_phase5_daily_operations import day_case  # noqa: F401

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(375, 812), (1366, 768)])
def test_reception_creates_invoice_and_exposes_print_on_same_day(
    live_server, client, salon, owner_membership, day_case, width, height,
):
    customer, _, _, appointment, day = day_case
    confirm_pending_appointment(salon=salon, appointment_id=appointment.pk)
    complete_appointment(salon=salon, appointment_id=appointment.pk)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    cookie = client.cookies[settings.SESSION_COOKIE_NAME].value

    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": width, "height": height},
            locale="fa-IR", reduced_motion="reduce",
        )
        context.add_cookies([{
            "name": settings.SESSION_COOKIE_NAME,
            "value": cookie,
            "url": live_server.url,
        }])
        origin = urlsplit(live_server.url).netloc
        external = []
        def local_only(route):
            if urlsplit(route.request.url).netloc != origin:
                external.append(route.request.url)
                route.abort()
            else:
                route.continue_()
        context.route("**/*", local_only)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        desk = reverse("reception:desk") + "?day=" + day.isoformat()
        response = page.goto(live_server.url + desk, wait_until="load")
        assert response and response.status == 200
        assert page.get_by_role("heading", name="میز پذیرش").is_visible()
        checkout = page.get_by_role("link", name="تسویه این نوبت")
        pw.expect(checkout).to_have_count(1)
        pw.expect(checkout).to_be_visible()
        expected = reverse("finance:checkout", args=[customer.pk]) + f"?appointment={appointment.pk}"
        assert checkout.get_attribute("href") == expected
        checkout.click()
        page.wait_for_url("**/checkout/*/?appointment=*")
        pw.expect(page.locator(".checkout-workspace--builder")).to_be_visible()
        pw.expect(page.locator(f'input[name="appointment"][value="{appointment.pk}"]')).to_be_checked()
        pw.expect(page.locator('input[name="cash"]')).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")
        page.locator('input[name="card"]').fill("800000")
        page.get_by_role("button", name="ثبت فاکتور و پرداخت").click()
        page.wait_for_url("**/invoices/*/")
        pw.expect(page.locator(".checkout-workspace--issued")).to_be_visible()
        pw.expect(page.get_by_role("button", name="چاپ / ذخیره PDF")).to_be_visible()
        issued_path = urlsplit(page.url).path

        page.goto(live_server.url + desk, wait_until="load")
        pw.expect(page.get_by_role("link", name="تسویه این نوبت")).to_have_count(0)
        issued = page.get_by_role("link", name="فاکتور این نوبت")
        pw.expect(issued).to_be_visible()
        assert issued.get_attribute("href") == issued_path
        issued.click()
        page.wait_for_url("**/invoices/*/")
        pw.expect(page.get_by_role("button", name="چاپ / ذخیره PDF")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")
        assert not external, external
        assert not errors, errors
        context.close()
        browser.close()
