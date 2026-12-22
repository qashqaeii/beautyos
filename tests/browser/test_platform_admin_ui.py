"""Chromium smoke coverage for the independent platform control center."""
from urllib.parse import urlsplit

import pytest
from django.conf import settings
from django.urls import reverse

from apps.accounts.models import User
from apps.platform_admin.models import SupportTicket

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(375, 812), (1366, 608), (1366, 768)])
def test_platform_control_center_responsive_and_private(
    live_server, client, owner_membership, width, height
):
    operator = User.objects.create_superuser(
        phone="+989101010017", full_name="مدیر مرکزی",
        password="platform-browser-only-password",
    )
    SupportTicket.objects.create(
        salon=owner_membership.salon,
        opened_by=owner_membership.user,
        title="پشتیبانی رزرو آنلاین",
    )
    client.force_login(operator)
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": width, "height": height},
            locale="fa-IR", reduced_motion="reduce",
        )
        context.add_cookies([{
            "name": settings.SESSION_COOKIE_NAME,
            "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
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
        routes = [
            reverse("platform_admin:overview"),
            reverse("platform_admin:salons"),
            reverse("platform_admin:users"),
            reverse("platform_admin:reports"),
            reverse("platform_admin:subscriptions"),
            reverse("platform_admin:support"),
            reverse("platform_admin:articles"),
            reverse("platform_admin:article_new"),
            reverse("platform_admin:audit"),
            reverse("platform_admin:system"),
            reverse("platform_admin:seo_dashboard"),
            reverse("platform_admin:seo_keywords"),
            reverse("platform_admin:seo_plans"),
            reverse("platform_admin:social_dashboard"),
            reverse("platform_admin:social_desk", args=["calendar"]),
            reverse("platform_admin:bi_dashboard"),
            reverse("platform_admin:bi_cohorts"),
            reverse("platform_admin:bi_roadmap"),
            reverse("platform_admin:support_center"),
            reverse("platform_admin:support_knowledge"),
            reverse("platform_admin:operations_health"),
            reverse("platform_admin:operations_registry"),
            reverse("platform_admin:platform_communications"),
            reverse("platform_admin:platform_workflows"),
            reverse("platform_admin:salon_detail", kwargs={"salon_id": owner_membership.salon_id}),
            reverse("platform_admin:user_detail", kwargs={"user_id": operator.pk}),
        ]
        for route in routes:
            response = page.goto(live_server.url + route, wait_until="load")
            assert response and response.status == 200, route
            assert page.locator(".pc-content h1").count() == 1, route
            assert page.locator(".pc-content h1").is_visible(), route
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3"), route
            assert page.locator("html").get_attribute("dir") == "rtl"
            assert page.locator('link[href*="beautyos-motion.css"]').count() == 1
            assert page.locator('script[src*="beautyos-motion.js"]').count() == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")

            assert page.locator('link[href*="phase7-ui-polish.css"]').count() == 1
        for finance_tab in ("overview", "revenue", "expenses", "budget", "refunds", "economics"):
            url = live_server.url + reverse("platform_admin:saas_finance") + "?days=30&tab=" + finance_tab
            response = page.goto(url, wait_until="load")
            assert response and response.status == 200, finance_tab
            assert page.locator(".fc-tabs a").count() == 6
            assert page.locator(".fc-tabs a[aria-current=page]").count() == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")
            if finance_tab == "revenue":
                assert "خریداران یکتا" in page.locator(".fc-kpis").inner_text()
                assert page.locator(".fc-revenue-trend polyline").count() == 2
                assert page.locator(".fc-donut-svg").is_visible()
                assert page.locator(".fc-recent-sales").is_visible()
                assert "سلامت اشتراک‌ها" not in page.locator(".finance-command").inner_text()
            if finance_tab == "overview":
                chart = page.locator(".fc-chart-svg")
                assert chart.locator("polyline").count() == 3
                assert chart.bounding_box()["width"] > 150
                assert chart.bounding_box()["height"] >= 170
                assert page.locator(".fc-card").count() == 6
                exported = page.request.get(url + "&export=csv")
                assert exported.status == 200
                assert "text/csv" in exported.headers["content-type"]
        legacy = live_server.url + reverse("platform_admin:reports") + "?tab=finance&days=7"
        response = page.goto(legacy, wait_until="load")
        assert response and response.status == 200
        assert reverse("platform_admin:saas_finance") + "?days=7" in page.url
        exported = page.request.get(legacy + "&export=csv")
        assert exported.status == 200
        assert "text/csv" in exported.headers["content-type"]
        for report_tab in ("overview", "growth", "salons", "retention", "sales", "support", "subscriptions"):
            report_url = live_server.url + reverse("platform_admin:reports") + "?days=7&tab=" + report_tab
            response = page.goto(report_url, wait_until="load")
            assert response and response.status == 200, report_tab
            assert page.locator(".ar-tabs a").count() == 7
            assert page.locator(".ar-tabs a[aria-current=page]").count() == 1
            assert page.locator(".ar-kpis .pc-kpi").count() >= 4
            if report_tab == "overview":
                assert "وصول خالص اشتراک" in page.locator(".ar-kpis").inner_text()
                assert "نوبت جدید" not in page.locator(".ar-kpis").inner_text()
            if report_tab in ("overview", "growth", "salons"):
                chart = page.locator(".ar-line-svg").first
                assert chart.locator(".ar-series").count() == 1
                assert chart.bounding_box()["width"] > 150
                assert chart.bounding_box()["height"] >= 170
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")
            exported = page.request.get(report_url + "&export=csv")
            assert exported.status == 200
            assert "text/csv" in exported.headers["content-type"]
        page.goto(live_server.url + reverse("platform_admin:salons"), wait_until="load")
        assert page.locator(".salon-directory .pc-directory__kpi").count() == 6
        assert page.locator("select[name=booking]").is_visible()
        assert page.locator("select[name=status] option[value=expiring]").count() == 1
        page.locator(".sd-more[data-dialog]").first.click()
        assert page.locator(".sd-dialog[open]").is_visible()
        page.locator(".sd-dialog[open] form button").click()
        assert page.locator(".sd-dialog[open]").count() == 0
        response = page.request.get(live_server.url + reverse("platform_admin:salons") + "?export=csv")
        assert response.status == 200
        assert "text/csv" in response.headers["content-type"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")
        page.goto(live_server.url + reverse("platform_admin:subscriptions"), wait_until="load")
        # Overview and operational filters now live on separate subscription tabs.
        assert page.locator(".sub-workspace .lead-tabs a[aria-current=page]").count() == 1
        page.locator('.sub-workspace .lead-tabs a[href="?tab=subscriptions"]').click()
        filters = page.locator("form.sub-ops-filter")
        assert filters.is_visible()
        assert filters.locator("select").count() == 4
        for name in ("plan", "status", "payment", "sort"):
            assert filters.locator(f"select[name={name}]").is_visible()
        filters.locator("select[name=payment]").select_option("none")
        filters.locator("button").click()
        assert "payment=none" in page.url
        assert page.locator("form.sub-ops-filter select[name=payment]").input_value() == "none"
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")
        page.goto(live_server.url + reverse("platform_admin:overview"), wait_until="load")
        assert page.locator(".ec-metrics > .pc-exec__kpi").count() == 6
        assert page.locator(".ec-workspace > .pc-exec__panel").count() == 2
        assert page.locator(".ec-action-list > a").count() == 4
        assert page.locator(".ec-departments > a").count() == 4
        page.locator("#executive-recent summary").click()
        assert page.locator(".pc-exec__primary > .pc-exec__panel").count() == 2
        assert page.locator(".ec-recent-secondary").is_visible()
        page.locator("#executive-recent summary").click()
        assert page.locator(".ec-departments").is_visible()
        assert page.locator("#platform-insights summary").is_visible()
        if width >= 961:
            assert page.locator(".pc-sidebar").evaluate(
                "(el) => getComputedStyle(el).overflowY === 'hidden'"
            )
            nav = page.locator("#pc-sidebar-navigation")
            assert nav.evaluate("(el) => getComputedStyle(el).overflowY === 'auto'")
            assert page.locator(".pc-sidebar__footer").is_visible()
            # Expanding/collapsing lower sections can leave the document scrolled.
            # A sticky sidebar must remain reachable while the document scrolls;
            # check the page heading after explicitly returning to the first fold.
            assert page.locator(".pc-sidebar").evaluate(
                "(el) => getComputedStyle(el).position === 'sticky'"
            )
            page.evaluate("window.scrollTo(0, 0)")
            pw.expect(page.locator(".pc-exec__heading")).to_be_in_viewport()

        page.locator("#platform-insights summary").click()
        assert page.locator("#platform-insights").get_attribute("open") is not None
        page.locator("#platform-insights summary").click()
        # CI normally requests reduced motion; no movement or counter rewrite is allowed.
        assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
        card = page.locator(".pc-exec__kpi").first
        if card.count():
            assert card.evaluate("(el) => getComputedStyle(el).translate === 'none' || getComputedStyle(el).translate === '0px'")
            before = card.locator("strong").first.inner_text()
            page.wait_for_timeout(100)
            assert card.locator("strong").first.inner_text() == before

        if width < 960:
            page.locator(".pc-mobile-menu summary").click()
            assert page.locator(".pc-mobile-menu nav").is_visible()
            page.locator(".pc-mobile-menu nav a").filter(has_text="سالن‌ها").click()
            assert page.url.endswith(reverse("platform_admin:salons"))
        else:
            assert page.locator(".pc-sidebar").is_visible()
        assert not external, external
        assert not errors, errors
        context.close()
        browser.close()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(1366,608),(375,812)])
def test_feedback_calendar_inside_dialog(live_server,client,width,height):
    operator=User.objects.create_superuser(phone="+989101010019",full_name="مدیر",password="browser-feedback-test")
    client.force_login(operator)
    with pw.sync_playwright() as playwright:
        browser=playwright.chromium.launch(headless=True)
        context=browser.new_context(viewport={"width":width,"height":height}, reduced_motion="reduce")
        context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":live_server.url}])
        page=context.new_page()
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        response=page.goto(live_server.url+reverse("platform_admin:customer_feedback")+"?new=1",wait_until="load")
        assert response.status==200
        dialog=page.locator("#sub-plan-dialog")
        assert dialog.is_visible()
        dialog.locator("[data-jalali-calendar-trigger]").click()
        popover=dialog.locator(".jalali-date__popover--portal")
        popover.wait_for(state="visible")
        popover.locator(".jalali-date__day:not([disabled])").first.click()
        popover.wait_for(state="hidden")
        assert dialog.locator("[data-jalali-iso]").input_value()
        assert dialog.is_visible()
        assert not errors,errors
        browser.close()
