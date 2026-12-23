"""Responsive verification of the shared agenda in both workspace shells."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.salons.models import SalonMembership
from apps.services.models import Service
from apps.staff.models import GuestProvider, SpecialistGuestLink, StaffProfile


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height,color_scheme", [(320, 720, "light"), (390, 844, "dark"), (1440, 900, "light")])
def test_shared_agenda_in_both_workspaces(live_server, client, settings, salon, salon_b, width, height, color_scheme):
    playwright = pytest.importorskip("playwright.sync_api")
    user = User.objects.create_user(phone="+989121115599")
    membership = SalonMembership.objects.create(salon=salon, user=user, role=SalonMembership.Role.SPECIALIST)
    profile = StaffProfile.objects.create(salon=salon, membership=membership)
    guest = GuestProvider.objects.create(salon=salon_b, name="همکار")
    SpecialistGuestLink.objects.create(guest=guest, user=user,
        salon_accepted_at=timezone.now(), specialist_accepted_at=timezone.now())
    guest_profile = StaffProfile.objects.create(salon=salon_b, guest=guest)
    start = timezone.localtime().replace(hour=10, minute=0, second=0, microsecond=0)
    for index, (venue, staff) in enumerate(((salon, profile), (salon_b, guest_profile))):
        customer = Customer.objects.create(salon=venue, full_name="مشتری برنامه " + str(index),
            phone="+989121115598")
        service = Service.objects.create(salon=venue, name="خدمت برنامه " + str(index),
            duration_minutes=30, price_toman=1000)
        Appointment.objects.create(salon=venue, staff=staff, customer=customer, service=service,
            start_at=start+timedelta(hours=index), end_at=start+timedelta(hours=index, minutes=30),
            status=Appointment.Status.CONFIRMED)
    client.force_login(user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={"width": width, "height": height}, locale="fa-IR", color_scheme=color_scheme)
            context.add_cookies([{"name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": live_server.url}])
            page = context.new_page()
            for url in (reverse("independent_specialist"), reverse("dashboard:specialist_workspace")):
                page.goto(live_server.url + url)
                agenda = page.locator('section[aria-labelledby="unified-agenda-title"]')
                playwright.expect(agenda).to_be_visible()
                assert page.evaluate("matchMedia(\'(prefers-color-scheme: dark)\').matches") == (color_scheme == "dark")
                playwright.expect(agenda.locator("strong").filter(has_text=salon_b.name).first).to_be_visible()
                assert "مشتری برنامه 1" not in agenda.inner_text()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), page.url
                page.locator("#global-location").select_option(value="salon:" + str(salon.pk))
                agenda.get_by_role("button", name="نمایش", exact=True).click()
                playwright.expect(page.locator("#global-location")).to_have_value("salon:" + str(salon.pk))
                playwright.expect(agenda.locator("strong").filter(has_text=salon_b.name)).to_have_count(0)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), page.url
            for route in ("independent_specialist_section", "dashboard:specialist_section"):
                page.goto(live_server.url + reverse(route, kwargs={"section": "calendar"}))
                original = page.url
                for ident in ("ua-book", "ua-block"):
                    trigger = page.locator('[data-ua-dialog-open="' + ident + '"]')
                    trigger.click()
                    dialog = page.locator("#" + ident)
                    playwright.expect(dialog).to_be_visible()
                    assert dialog.evaluate("el => el.matches(':modal')")
                    assert page.url == original
                    assert dialog.evaluate("el => el.getBoundingClientRect().width <= innerWidth")
                    assert dialog.evaluate("el => { const r = el.getBoundingClientRect(); return r.left >= -2 && r.right <= innerWidth + 2; }")
                    fields = dialog.locator("[data-jalali-date]")
                    playwright.expect(fields).to_have_count(1 if ident == "ua-book" else 2)
                    field = fields.first
                    field.locator("[data-jalali-calendar-trigger]").click()
                    popover = dialog.locator(".jalali-date__popover:visible")
                    playwright.expect(popover).to_have_count(1)
                    assert popover.evaluate("el => !!el.closest('dialog.ua-dialog')")
                    popover.get_by_role("button", name="امروز", exact=True).click()
                    playwright.expect(popover).to_have_count(0)
                    assert field.locator("[data-jalali-iso]").input_value() == timezone.localdate().isoformat()
                    dialog.get_by_role("link", name="انصراف").click()
                    playwright.expect(dialog).not_to_be_visible()
                    playwright.expect(trigger).to_be_focused()
                    assert page.url == original
                page.locator('[data-ua-dialog-open="ua-book"]').click()
                page.keyboard.press("Escape")
                playwright.expect(page.locator("#ua-book")).not_to_be_visible()
        finally:
            browser.close()
