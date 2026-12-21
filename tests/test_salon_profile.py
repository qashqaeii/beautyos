"""Salon profile / settings page — access, edits, logo, hours, tenant."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils.text import slugify

from apps.accounts.models import User
from apps.salons.models import SalonMembership, SalonWorkHours
from apps.staff.models import StaffProfile, StaffWorkHours
from apps.services.models import Service


def _profile_post_payload(salon, **overrides):
    data = {
        "form_kind": "profile",
        "name": salon.name,
        "slug": slugify(salon.slug or salon.name, allow_unicode=False) or "salon-alpha",
        "tagline": salon.tagline or "",
        "description": salon.description or "",
        "public_phone": salon.public_phone or "",
        "address": salon.address or "",
        "city": salon.city or "",
        "instagram": "",
        "whatsapp": "",
        "is_accepting_bookings": "on",
        "is_active": "on",
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
def test_salon_profile_page_renders(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    response = client.get("/settings/")
    assert response.status_code == 200
    html = response.content.decode()
    assert "اطلاعات سالن" in html
    assert owner_membership.salon.name in html


@pytest.mark.django_db
def test_sole_owner_sees_settings_when_session_targets_manager_role(client, user, salon, salon_b):
    """Owner with one salon + manager on another: tenant resolves to owner salon."""
    SalonMembership.objects.create(user=user, salon=salon, role=SalonMembership.Role.OWNER)
    SalonMembership.objects.create(user=user, salon=salon_b, role=SalonMembership.Role.MANAGER)
    client.force_login(user)
    session = client.session
    session["active_salon_id"] = str(salon_b.id)
    session.save()
    html = client.get("/app/").content.decode()
    assert client.session["active_salon_id"] == str(salon.id)
    # Settings moved to the grouped management hub to avoid duplicate navigation.
    assert f'href="{reverse("dashboard:management")}"' in html
    management = client.get(reverse("dashboard:management"))
    assert management.status_code == 200
    assert any(link["url"] == reverse("salons_settings:home") for link in management.context["links"])
    assert 'href="/settings/"' in management.content.decode()
    assert "اطلاعات سالن" in management.content.decode()
    assert client.get(reverse("salons_settings:home")).status_code == 200


@pytest.mark.django_db
def test_manager_only_user_has_no_salon_settings_nav(client, salon):
    mgr_user = User.objects.create_user(phone="+989121234590", full_name="مدیر تنها")
    manager = SalonMembership.objects.create(
        user=mgr_user,
        salon=salon,
        role=SalonMembership.Role.MANAGER,
    )
    client.force_login(manager.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()
    html = client.get("/app/").content.decode()
    assert "maison-sidebar__extras" not in html
    management = client.get(reverse("dashboard:management"))
    assert management.status_code == 200
    assert all(link["url"] != reverse("salons_settings:home") for link in management.context["links"])
    assert client.get(reverse("salons_settings:home")).status_code == 403


@pytest.mark.django_db
def test_owner_sidebar_extras_shows_salon_settings_link(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    html = client.get("/app/").content.decode()
    # Settings moved to the grouped management hub to avoid duplicate navigation.
    assert f'href="{reverse("dashboard:management")}"' in html
    management = client.get(reverse("dashboard:management"))
    assert management.status_code == 200
    assert any(link["url"] == reverse("salons_settings:home") for link in management.context["links"])
    assert 'href="/settings/"' in management.content.decode()
    assert "اطلاعات سالن" in management.content.decode()
    assert client.get(reverse("salons_settings:home")).status_code == 200


@pytest.mark.django_db
def test_salon_profile_update_name_and_phone(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    salon = owner_membership.salon
    payload = _profile_post_payload(
        salon, name="سالن به‌روز", public_phone="09121112233", city="اصفهان", address="خیابان تست"
    )
    resp = client.post("/settings/", payload)
    assert resp.status_code == 302
    salon.refresh_from_db()
    assert salon.name == "سالن به‌روز"
    assert salon.public_phone == "09121112233"
    assert salon.city == "اصفهان"


@pytest.mark.django_db
def test_salon_profile_rejects_invalid_logo(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    salon = owner_membership.salon
    bad = SimpleUploadedFile("x.txt", b"not an image", content_type="text/plain")
    payload = _profile_post_payload(salon)
    resp = client.post("/settings/", {**payload, "logo": bad})
    assert resp.status_code == 200
    assert "فرمت مجاز" in resp.content.decode() or "لوگو" in resp.content.decode()


@pytest.mark.django_db
def test_salon_profile_accepts_valid_logo(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    salon = owner_membership.salon
    png_1x1 = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
        b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    img = SimpleUploadedFile("logo.png", png_1x1, content_type="image/png")
    payload = _profile_post_payload(salon)
    resp = client.post("/settings/", {**payload, "logo": img})
    assert resp.status_code == 302
    salon.refresh_from_db()
    assert salon.logo


@pytest.mark.django_db
def test_salon_profile_specialist_forbidden(client, owner_membership):
    from apps.accounts.models import User
    from apps.staff.models import StaffProfile

    specialist_user = User.objects.create_user(phone="+989121000088", full_name="متخصص")
    membership = SalonMembership.objects.create(
        user=specialist_user,
        salon=owner_membership.salon,
        role=SalonMembership.Role.SPECIALIST,
        is_active=True,
    )
    StaffProfile.objects.create(salon=owner_membership.salon, membership=membership, display_name="متخصص")
    client.force_login(specialist_user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    assert client.get("/settings/").status_code == 403


@pytest.mark.django_db
def test_salon_profile_tenant_isolation(client, owner_membership, salon_b):
    from apps.accounts.models import User

    other_owner = User.objects.create_user(phone="+989121000077", full_name="مالک ب")
    SalonMembership.objects.create(user=other_owner, salon=salon_b, role=SalonMembership.Role.OWNER, is_active=True)
    client.force_login(other_owner)
    session = client.session
    session["active_salon_id"] = str(salon_b.id)
    session.save()
    payload = _profile_post_payload(salon_b, name="نام سالن ب")
    client.post("/settings/", payload)
    owner_membership.salon.refresh_from_db()
    assert owner_membership.salon.name != "نام سالن ب" or owner_membership.salon.pk != salon_b.pk


@pytest.mark.django_db
def test_salon_profile_save_work_hours(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    post = {"form_kind": "hours"}
    for wd in range(7):
        if wd == 6:
            post[f"wh_{wd}_closed"] = "on"
        else:
            post[f"wh_{wd}_start"] = "09:00"
            post[f"wh_{wd}_end"] = "18:00"
    resp = client.post("/settings/", post)
    assert resp.status_code == 302
    assert SalonWorkHours.objects.filter(salon=owner_membership.salon, weekday=0).exists()
    assert not StaffProfile.objects.filter(membership=owner_membership).exists()
    assert not StaffWorkHours.objects.filter(salon=owner_membership.salon).exists()


@pytest.mark.django_db
def test_salon_profile_csrf_required(client, owner_membership):
    client = client.__class__(enforce_csrf_checks=True)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    payload = _profile_post_payload(owner_membership.salon)
    assert client.post("/settings/", payload).status_code == 403


@pytest.mark.django_db
def test_salon_profile_public_link(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    html = client.get("/settings/").content.decode()
    assert reverse("salons_public:landing", kwargs={"slug": owner_membership.salon.slug}) in html

@pytest.mark.django_db
def test_reading_salon_settings_does_not_create_specialist(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    assert not StaffProfile.objects.filter(membership=owner_membership).exists()
    page = client.get(reverse("salons_settings:home"))
    assert page.status_code == 200
    assert "ساعات باز بودن سالن مستقل" in page.content.decode()
    assert not StaffProfile.objects.filter(membership=owner_membership).exists()
    assert not StaffWorkHours.objects.filter(salon=owner_membership.salon).exists()


@pytest.mark.django_db
def test_booking_activation_requires_real_operational_readiness(client, owner_membership):
    salon = owner_membership.salon
    salon.is_accepting_bookings = False
    salon.save(update_fields=["is_accepting_bookings"])
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()

    payload = _profile_post_payload(salon, public_phone="09121112233")
    rejected = client.post(reverse("salons_settings:home"), payload)
    assert rejected.status_code == 200
    assert "رزرو آنلاین فعال نشد" in rejected.content.decode()
    assert "is_accepting_bookings" in rejected.context["profile_form"].errors
    salon.refresh_from_db()
    assert not salon.is_accepting_bookings

    service = Service.objects.create(
        salon=salon, name="مانیکور", duration_minutes=30,
        price_toman=550000, is_public=True, is_active=True,
    )
    specialist = StaffProfile.objects.create(
        salon=salon, membership=owner_membership, display_name="متخصص",
        is_bookable=True, is_active=True,
    )
    specialist.services.add(service)
    StaffWorkHours.objects.create(
        salon=salon, staff=specialist, weekday=0,
        start_time="09:00", end_time="18:00",
    )
    SalonWorkHours.objects.create(
        salon=salon, weekday=0,
        start_time="10:00", end_time="17:00",
    )
    accepted = client.post(reverse("salons_settings:home"), payload)
    assert accepted.status_code == 302
    salon.refresh_from_db()
    assert salon.is_accepting_bookings


@pytest.mark.django_db
def test_salon_hours_and_staff_hours_are_independent(client, owner_membership):
    salon = owner_membership.salon
    staff = StaffProfile.objects.create(
        salon=salon, membership=owner_membership,
        display_name="متخصص", is_bookable=True,
    )
    StaffWorkHours.objects.create(
        salon=salon, staff=staff, weekday=0,
        start_time="08:00", end_time="16:00",
    )
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    post = {"form_kind": "hours"}
    for weekday in range(7):
        if weekday == 6:
            post[f"wh_{weekday}_closed"] = "on"
        else:
            post[f"wh_{weekday}_start"] = "11:00"
            post[f"wh_{weekday}_end"] = "20:00"
    saved = client.post(reverse("salons_settings:home"), post)
    assert saved.status_code == 302
    personal = StaffWorkHours.objects.get(staff=staff, weekday=0)
    business = SalonWorkHours.objects.get(salon=salon, weekday=0)
    assert personal.start_time.strftime("%H:%M") == "08:00"
    assert business.start_time.strftime("%H:%M") == "11:00"


@pytest.mark.django_db
def test_online_booking_tab_exposes_real_booking_url(client, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    response = client.get(reverse("salons_settings:home") + "?tab=booking")
    assert response.status_code == 200
    assert response.context["active_tab"] == "booking"
    assert reverse("salons_public:booking_start", kwargs={"slug": owner_membership.salon.slug}) in response.content.decode()
    assert reverse("salons_settings:booking_qr") in response.content.decode()


@pytest.mark.django_db
def test_online_booking_qr_is_png_and_owner_only(client, owner_membership):
    url = reverse("salons_settings:booking_qr")
    assert client.get(url).status_code in (302, 403)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(owner_membership.salon_id)
    session.save()
    response = client.get(url)
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert response["Cache-Control"] == "private, no-store"


@pytest.mark.django_db
def test_paused_booking_page_is_friendly_but_other_steps_remain_guarded(client, owner_membership):
    salon = owner_membership.salon
    salon.is_active = True
    salon.is_accepting_bookings = False
    salon.save(update_fields=["is_active", "is_accepting_bookings"])
    start = reverse("salons_public:booking_start", kwargs={"slug": salon.slug})
    response = client.get(start)
    assert response.status_code == 200
    assert "رزرو آنلاین فعلاً غیرفعال است" in response.content.decode()
    assert client.get(reverse("salons_public:booking_staff", kwargs={"slug": salon.slug})).status_code == 404


@pytest.mark.django_db
def test_booking_activation_rejection_preserves_saved_state_and_lists_missing_fields(client, owner_membership):
    salon = owner_membership.salon
    salon.is_accepting_bookings = False
    salon.public_phone = ""
    salon.save(update_fields=["is_accepting_bookings", "public_phone"])
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.id)
    session.save()
    response = client.post(reverse("salons_settings:home"), _profile_post_payload(salon))
    assert response.status_code == 200
    assert "شماره تماس عمومی سالن" in response.content.decode()
    salon.refresh_from_db()
    assert salon.is_accepting_bookings is False
