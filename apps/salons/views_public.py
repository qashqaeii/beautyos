"""Salon storefronts: one branded editorial layout with tenant-safe public data."""
import re
from urllib.parse import urlparse

from django.shortcuts import get_object_or_404, render

from apps.core.utils.phone import normalize_iran_mobile
from apps.portfolio.models import PortfolioItem
from apps.salons.models import Salon, SalonSettings, SalonWorkHours
from apps.salons.themes import css_variables_inline_public
from apps.services.models import Service
from apps.staff.models import StaffProfile
from apps.website.seo import meta, salon_schema


_THEME_TEMPLATES = {
    Salon.PublicTheme.ELEGANT_BEAUTY: "public/themes/elegant_beauty.html",
    Salon.PublicTheme.MODERN_BARBER: "public/themes/modern_barber.html",
    Salon.PublicTheme.MINIMAL_STUDIO: "public/themes/minimal_studio.html",
}


def _telephone_href(raw):
    digits = re.sub(r"[\s()\-]", "", (raw or "").strip())
    return "tel:" + digits if re.fullmatch(r"\+?[0-9]{8,15}", digits) else None


def _instagram_url(raw):
    raw = (raw or "").strip().lstrip("@")
    if re.fullmatch(r"[A-Za-z0-9._]{1,30}", raw):
        return f"https://www.instagram.com/{raw}/"
    parsed = urlparse(raw)
    if parsed.scheme == "https" and parsed.hostname in ("instagram.com", "www.instagram.com"):
        return raw
    return None


def _whatsapp_url(raw):
    raw = (raw or "").strip()
    try:
        number = normalize_iran_mobile(raw)
        return f"https://wa.me/{number.removeprefix('+')}"
    except ValueError:
        parsed = urlparse(raw)
        if parsed.scheme == "https" and parsed.hostname in ("wa.me", "api.whatsapp.com"):
            return raw
    return None


def public_landing(request, slug):
    salon = get_object_or_404(Salon, slug=slug, is_active=True)
    from apps.salons.entitlements import entitlements_for
    from apps.salons.models import SalonMembership
    solo = entitlements_for(salon).is_solo
    from apps.appointments.public_booking import public_booking_staff
    eligible_staff = public_booking_staff(salon)
    owner_profile = eligible_staff.order_by("pk").first() if solo else None
    service_qs = Service.scoped(salon).filter(
        is_active=True, is_public=True, is_deleted=False,
    )
    if solo:
        service_qs = service_qs.filter(staff_members=owner_profile) if owner_profile else service_qs.none()
    services = list(service_qs.select_related("category").order_by("sort_order", "name", "pk")[:60])
    staff = list(eligible_staff.select_related("membership__user").order_by("display_name")[:30])
    public_booking_available = salon.is_accepting_bookings and (not solo or bool(owner_profile and services and owner_profile.work_hours.filter(is_closed=False).exists()))
    from django.db.models import Q
    portfolio_qs = PortfolioItem.scoped(salon).filter(is_published=True, is_deleted=False).filter(
        Q(service__isnull=True) | Q(service__salon=salon, service__is_public=True,
                                      service__is_active=True, service__is_deleted=False))
    portfolio = list(portfolio_qs.select_related("service").order_by("sort_order", "-created_at", "pk")[:12])
    bookable_ids = set(service_qs.filter(staff_members__in=eligible_staff).values_list("pk", flat=True))
    for service in services:
        service.public_can_book = public_booking_available and service.pk in bookable_ids
    for item in portfolio:
        item.public_can_book = public_booking_available and item.service_id in bookable_ids
    # Category names are never read from a different tenant.
    for service in services:
        service.public_category = service.category.name if service.category and service.category.salon_id == salon.pk and service.category.is_active and not service.category.is_deleted else ""

    hours = list(SalonWorkHours.objects.filter(salon=salon).order_by("weekday"))
    onboarding_done = SalonSettings.objects.filter(
        salon=salon, onboarding_completed_at__isnull=False,
    ).exists()
    template = _THEME_TEMPLATES.get(
        salon.public_theme, _THEME_TEMPLATES[Salon.PublicTheme.MINIMAL_STUDIO]
    )
    description = (
        salon.description or salon.tagline
        or f"معرفی خدمات، متخصصان، ساعات فعالیت و رزرو آنلاین {salon.name}"
    )
    return render(request, template, {
        "salon": salon,
        "solo_public": solo,
        "public_booking_available": public_booking_available,
        "services": services,
        "staff_list": staff,
        "portfolio": portfolio,
        "salon_hours": hours,
        "salon_phone_href": _telephone_href(salon.public_phone),
        "salon_instagram_url": _instagram_url(salon.instagram),
        "salon_whatsapp_url": _whatsapp_url(salon.whatsapp),
        "public_theme_style": css_variables_inline_public(),
        **meta(
            request,
            f"{salon.name} | خدمات و رزرو آنلاین",
            description,
            canonical=salon.get_public_url(),
            schema=salon_schema(request, salon, services),
            image=salon.cover_image.url if salon.cover_image else None,
            robots=(
                "index,follow" if public_booking_available and onboarding_done
                else "noindex,follow"
            ),
        ),
    })
