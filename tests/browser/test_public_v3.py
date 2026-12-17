"""Real Chromium responsive public site and salon storefront smoke tests."""
from urllib.parse import urlsplit

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.website.models import BlogPost

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(390, 844), (1366, 768)])
def test_public_v3_pages_are_responsive_and_offline_first(
    live_server, salon, width, height
):
    article = BlogPost.objects.create(
        title="مراقبت از سالن زیبایی زنانه", slug="salon-care-guide",
        summary="راهنمای مدیریت مشتریان و خدمات سالن",
        body="متن مقاله راهنما برای مدیران سالن.",
        status=BlogPost.Status.PUBLISHED, published_at=timezone.now(),
    )
    pages = [
        reverse("website:home"), reverse("website:features"),
        reverse("website:blog"),
        reverse("website:blog_post", kwargs={"slug": article.slug}),
        reverse("website:faq"), reverse("website:contact"),
        reverse("website:privacy"), reverse("website:terms"),
        reverse("salons_public:landing", kwargs={"slug": salon.slug}),
    ]
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": width, "height": height},
            locale="fa-IR", reduced_motion="reduce",
        )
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
        js_errors = []
        page.on("pageerror", lambda error: js_errors.append(str(error)))
        for url in pages:
            response = page.goto(live_server.url + url, wait_until="load")
            assert response and response.status == 200, url
            assert page.locator("html").get_attribute("dir") == "rtl", url
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 3"), url
            assert page.locator('link[rel="canonical"]').count() == 1, url
        page.goto(live_server.url + reverse("website:blog"), wait_until="load")
        assert page.locator(".pub3-blog-card").count() == 1
        page.get_by_label("جستجو در مقالات").fill("مراقبت")
        page.get_by_role("button", name="جستجو").click()
        assert "q=" in page.url
        assert page.locator(".pub3-blog-card").count() == 1
        page.goto(live_server.url + reverse("website:contact"), wait_until="load")
        assert page.locator("form.pub3-contact-form input[name='name']").is_visible()
        assert page.locator("form.pub3-contact-form textarea[name='message']").is_visible()
        page.goto(live_server.url + reverse("salons_public:landing", kwargs={"slug": salon.slug}), wait_until="load")
        assert page.locator(".pub3-salon__hero").count() == 1
        if width < 650 and salon.is_accepting_bookings:
            assert page.locator(".pub3-salon__mobile-book").is_visible()
        assert not external, external
        assert not js_errors, js_errors
        context.close()
        browser.close()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(390, 844), (1366, 768)])
def test_interactive_beauty_props_never_cover_public_navigation(live_server, width, height):
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
        page.goto(live_server.url + reverse("website:home"), wait_until="load")
        portal = page.locator(".luna-beauty-portal")
        pw.expect(portal.locator("button[data-item]")).to_have_count(4)
        for offset in (0, 100, 240, 700, 0):
            page.evaluate("(offset) => window.scrollTo(0, offset)", offset)
            page.wait_for_function("""() => {
                const nav = document.querySelector('.public-nav').getBoundingClientRect();
                const portal = document.querySelector('.luna-beauty-portal');
                const bottom = nav.top < innerHeight && nav.bottom > 0 ? Math.ceil(Math.min(innerHeight, nav.bottom)) : 0;
                return parseFloat(getComputedStyle(portal).getPropertyValue('--beauty-nav-bottom')) === bottom
                    && getComputedStyle(portal).clipPath.startsWith('inset(');
            }""")
            assert page.evaluate("""() => {
                const nav = document.querySelector('.public-nav');
                const r = nav.getBoundingClientRect();
                if (r.bottom <= 0 || r.top >= innerHeight) return true;
                const y = (Math.max(0,r.top) + Math.min(innerHeight,r.bottom))/2;
                for(let x=5; x<document.documentElement.clientWidth; x+=10){
                    if(document.elementFromPoint(x,y)?.closest('.luna-beauty-portal')) return false;
                }
                return true;
            }""")
        # The portal is still interactive outside the protected navigation area.
        page.locator("[data-beauty-reset]").click()
        assert portal.locator("button[data-item='blush']").is_visible()
        browser.close()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(390, 844), (1366, 768)])
def test_public_portfolio_lightbox_navigation_and_close(live_server, salon, width, height):
    """A real browser opens the gallery without navigation and closes with Escape."""
    from io import BytesIO
    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image
    from apps.portfolio.models import PortfolioItem

    def photo(name):
        data = BytesIO()
        Image.new("RGB", (40, 50), "white").save(data, format="PNG")
        return SimpleUploadedFile(name, data.getvalue(), content_type="image/png")

    for index in range(2):
        PortfolioItem.objects.create(
            salon=salon, title=f"نمونه {index + 1}", image=photo(f"gallery-{index}.png"),
            category="مو", is_published=True,
        )
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": width, "height": height}, locale="fa-IR")
        page_errors = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        url = live_server.url + reverse("salons_public:landing", kwargs={"slug": salon.slug})
        page.goto(url, wait_until="load")
        first_photo = page.locator("[data-pub3-photo]").first
        first_photo.click()
        viewer = page.locator(".pub3-lightbox")
        assert viewer.evaluate("(el) => el.open")
        assert page.url == url
        assert page.locator("[data-pub3-photo-count]").inner_text() == "1 / 2"
        page.locator("[data-pub3-next]").click()
        assert page.locator("[data-pub3-photo-count]").inner_text() == "2 / 2"
        if width == 390:
            # Simulate a real horizontal touch gesture on the stage.
            page.locator(".pub3-lightbox__stage").evaluate("""stage => {
                const touch = (x, y) => ({clientX:x, clientY:y});
                const start = new Event('touchstart', {bubbles:true});
                Object.defineProperty(start, 'touches', {value:[touch(300, 200)]});
                stage.dispatchEvent(start);
                const end = new Event('touchend', {bubbles:true});
                Object.defineProperty(end, 'changedTouches', {value:[touch(100, 205)]});
                stage.dispatchEvent(end);
            }""")
            assert page.locator("[data-pub3-photo-count]").inner_text() == "1 / 2"
        page.keyboard.press("Escape")
        assert not viewer.evaluate("(el) => el.open")
        assert first_photo.evaluate("(el) => document.activeElement === el")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 3")
        assert not page_errors, page_errors
        browser.close()


@pytest.mark.django_db(transaction=True)
def test_public_empty_service_folder_has_accessible_placeholder(live_server, salon):
    from apps.services.models import Service

    service = Service.objects.create(
        salon=salon, name="خدمت آزمایشی", is_active=True, is_public=True,
    )
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 390, "height": 844}, locale="fa-IR")
        page.goto(live_server.url + reverse("salons_public:landing", kwargs={"slug": salon.slug}), wait_until="load")
        folder = page.locator(".pub3-folder").filter(has_text=service.name)
        assert folder.count() == 1
        assert folder.locator(".pub3-folder__empty-art").count() == 1
        folder.click()
        assert page.locator(".pub3-folder-gallery__empty").is_visible()
        assert page.locator("#portfolio").is_visible()
        browser.close()
