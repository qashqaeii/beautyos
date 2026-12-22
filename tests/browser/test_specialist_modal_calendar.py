"""Calendar positioning must be correct inside real native modal dialogs."""
import pytest
from django.conf import settings
from django.urls import reverse
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.staff.models import StaffProfile

pw = pytest.importorskip("playwright.sync_api")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("width,height", [(390,844), (1366,608)])
def test_specialist_calendar_stays_inside_dialog(live_server, client, salon, width, height):
    user = User.objects.create_user(phone="+989121239901")
    member = SalonMembership.objects.create(salon=salon, user=user, role=SalonMembership.Role.SPECIALIST)
    StaffProfile.objects.create(salon=salon, membership=member)
    client.force_login(user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width":width,"height":height}, reduced_motion="reduce")
        context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,
                              "value":client.cookies[settings.SESSION_COOKIE_NAME].value,
                              "url":live_server.url}])
        page = context.new_page()
        for path, selector in [
            (reverse("dashboard:specialist_section", kwargs={"section":"tasks"})+"?modal=create", "#st-dialog"),
            (reverse("dashboard:specialist_requests")+"?kind=leave", "#sr-dialog"),
        ]:
            response = page.goto(live_server.url+path, wait_until="load")
            assert response.status == 200
            dialog = page.locator(selector)
            pw.expect(dialog).to_be_visible()
            field = dialog.locator("[data-jalali-date]").first
            field.locator("[data-jalali-calendar-trigger]").click()
            pop = dialog.locator(".jalali-date__popover:visible")
            pw.expect(pop).to_have_count(1)
            page.wait_for_function("""selector => {
                const d=document.querySelector(selector), p=d.querySelector('.jalali-date__popover:not([style*="display: none"])');
                if (!p || p.style.position !== 'absolute') return false;
                const a=d.getBoundingClientRect(), b=p.getBoundingClientRect();
                const icon=d.querySelector("[data-jalali-calendar-trigger]").getBoundingClientRect();
                const expectedLeft=Math.max(Math.max(8,a.left+8),Math.min(icon.left+(icon.width-b.width)/2,Math.min(innerWidth-8,a.right-8)-b.width));
                if (Math.abs(b.left-expectedLeft)>2) return false;
                if (icon.top-Math.max(8,a.top+8)-6 >= 220 && Math.abs(b.bottom-(icon.top-6))>3) return false;
                return b.width>0 && b.left>=Math.max(0,a.left)-1 && b.right<=Math.min(innerWidth,a.right)+1
                    && b.top>=Math.max(0,a.top)-1 && b.bottom<=Math.min(innerHeight,a.bottom)+1;
            }""", arg=selector)
            pop.get_by_role("button", name="امروز", exact=True).click()
            if selector == "#sr-dialog":
                pw.expect(pop.get_by_label("ساعت انتخابی")).to_be_visible()
                pop.get_by_label("ساعت انتخابی").fill("10:30")
                pop.get_by_role("button", name="تأیید انتخاب", exact=True).click()
            pw.expect(pop).to_have_count(0)
            assert field.locator("[data-jalali-iso]").input_value()
        browser.close()
