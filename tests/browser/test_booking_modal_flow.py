"""Browser regression for the shared internal booking dialog."""
import pytest
from django.conf import settings
from django.urls import reverse
from apps.services.models import Service, ServiceCategory
from apps.staff.models import StaffProfile

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.django_db(transaction=True)
def test_booking_dialog_service_staff_and_close_without_reload(live_server, client, salon, owner_membership):
    category = ServiceCategory.objects.create(salon=salon, name="خدمات تست رزرو")
    service = Service.objects.create(salon=salon, category=category, name="خدمت تست رزرو", duration_minutes=30, price_toman=100_000)
    staff, _ = StaffProfile.objects.get_or_create(
        salon=salon, membership=owner_membership,
        defaults={"display_name": "متخصص تست", "is_bookable": True},
    )
    staff.services.add(service)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
        context.add_cookies([{
            "name": settings.SESSION_COOKIE_NAME,
            "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
            "url": live_server.url,
        }])
        page = context.new_page()
        response = page.goto(live_server.url + reverse("appointments:calendar") + "?book=1", wait_until="load")
        assert response.status == 200
        dialog = page.locator(".appointment-booking-modal")
        pw.expect(dialog).to_be_visible()
        pw.expect(page.locator("body")).to_have_css("overflow", "hidden")
        service_select = dialog.locator('select[name="service"]')
        service_select.select_option(str(service.pk))
        staff_select = dialog.locator('select[name="staff"]')
        pw.expect(staff_select).to_be_enabled()
        staff_select.select_option(str(staff.pk))
        assert staff_select.input_value() == str(staff.pk)
        assert dialog.locator(".appt-choice-trigger").count() >= 2
        # Changing the service must not leave an incompatible specialist selected.
        service_select.select_option("")
        assert staff_select.input_value() == ""
        pw.expect(staff_select).to_be_disabled()
        staff_trigger = dialog.locator(".appt-choice-trigger").last
        pw.expect(staff_trigger).to_be_disabled()
        service_select.select_option(str(service.pk))
        pw.expect(staff_select).to_be_enabled()
        pw.expect(staff_trigger).to_be_enabled()
        dialog.get_by_role("button", name="انصراف", exact=True).last.click()
        pw.expect(dialog).to_be_hidden()
        pw.expect(page.locator("body")).not_to_have_css("overflow", "hidden")
        assert page.url.split("?")[0].endswith(reverse("appointments:calendar"))
        browser.close()
