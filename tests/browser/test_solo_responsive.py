"""Mobile regression coverage for the independent-provider product."""
from datetime import time, timedelta
from urllib.parse import urlsplit

import pytest
from django.conf import settings
from django.urls import reverse
from django.utils import timezone

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(320,720),(390,844),(768,1024)])
def test_solo_mobile_workspace(live_server, client, salon, owner_membership, width, height):
    from apps.appointments.models import Appointment
    from apps.customers.models import Customer
    from apps.inventory.models import InventoryItem
    from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
    from apps.salons.models import SalonWorkHours
    from apps.services.models import Service
    from apps.staff.models import StaffProfile, StaffWorkHours

    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-responsive", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active",
        starts_at=now-timedelta(days=1), ends_at=now+timedelta(days=30))
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership,
        defaults={"display_name":"متخصص مستقل", "is_active":True, "is_bookable":True})
    staff.is_active = staff.is_bookable = True
    staff.save(update_fields=["is_active","is_bookable"])
    service = Service.objects.create(salon=salon, name="خدمت مراقبت و زیبایی با عنوان طولانی", duration_minutes=60, price_toman=1250000)
    staff.services.add(service)
    for weekday in range(7):
        StaffWorkHours.objects.update_or_create(salon=salon, staff=staff, weekday=weekday,
            defaults={"start_time":time(9),"end_time":time(18),"is_closed":False})
        SalonWorkHours.objects.update_or_create(salon=salon, weekday=weekday,
            defaults={"start_time":time(9),"end_time":time(18),"is_closed":False})
    salon.public_phone = "+989121234567"
    salon.is_accepting_bookings = True
    salon.save(update_fields=["public_phone","is_accepting_bookings"])
    customer = Customer.objects.create(salon=salon, full_name="مشتری آزمایشی با نام و نام خانوادگی طولانی", phone="+989121234998")
    at = now-timedelta(hours=2)
    appt = Appointment.objects.create(salon=salon, staff=staff, customer=customer, service=service,
        start_at=at, end_at=at+timedelta(hours=1), completed_at=at+timedelta(hours=1),
        price_toman=1250000, status=Appointment.Status.COMPLETED)
    InventoryItem.objects.create(salon=salon, name="مواد مصرفی تخصصی با عنوان طولانی", quantity=3,
        minimum_quantity=5, purchase_price_toman=150000)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    routes = [
        reverse("dashboard:home"),
        reverse("appointments:calendar"),
        reverse("reception:desk"),
        reverse("appointments:detail", args=[appt.pk]),
        "/customers/",
        reverse("customers:detail", args=[customer.pk]),
        reverse("retention:queue"),
        reverse("finance:overview")+"?tab=reports",
        reverse("finance:checkout", args=[customer.pk]),
        reverse("inventory:list"),
        reverse("finance:materials")+f"?appointment={appt.pk}&origin=solo",
        reverse("salons_settings:home"),
    ]
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width":width,"height":height}, locale="fa-IR", reduced_motion="reduce")
        context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,
            "value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":live_server.url}])
        origin = urlsplit(live_server.url).netloc
        context.route("**/*", lambda route: route.continue_() if urlsplit(route.request.url).netloc in ("",origin) else route.abort())
        page = context.new_page()
        try:
            for path in routes:
                response = page.goto(live_server.url+path, wait_until="load", timeout=20000)
                assert response and response.status == 200, path
                assert urlsplit(page.url).path == urlsplit(path).path, path
                pw.expect(page.locator(".solo-workspace-shell")).to_be_visible()
                assert page.evaluate("document.documentElement.dir") == "rtl"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"), path
                if path == reverse("dashboard:home"):
                    pw.expect(page.locator(".dashboard-overview")).to_be_visible()
                    pw.expect(page.locator(".overview-kpis")).to_be_visible()
                    assert page.locator(".dashboard-stat-grid--adaptive > *").count() > 0
                    assert page.locator(".overview-section-heading").evaluate(
                        "(el) => el.getBoundingClientRect().width <= innerWidth + 2"
                    ), "overview heading overflows the mobile viewport"
            page.goto(live_server.url+reverse("salons_settings:home"), wait_until="load")
            page.get_by_role("button", name="رزرو آنلاین", exact=True).click()
            link = page.locator("#ss-booking-url")
            pw.expect(link).to_be_visible()
            assert urlsplit(link.input_value()).path == reverse("salons_public:booking_start", kwargs={"slug":salon.slug})
            public = reverse("salons_public:booking_start", kwargs={"slug":salon.slug})
            response = page.goto(live_server.url+public, wait_until="load")
            assert response and response.status == 200
            assert page.locator(".solo-booking-stepper li").count() == 5
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")
        finally:
            context.close()
            browser.close()

