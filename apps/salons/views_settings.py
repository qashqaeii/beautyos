from io import BytesIO

import qrcode
from django.http import HttpResponse
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from apps.salons import onboarding_wizard as ow
from apps.salons.decorators import salon_required
from apps.salons.forms_settings import SalonProfileForm, SalonRetentionSettingsForm
from apps.salons.permissions_policy import P_SALON_SETTINGS, require_permission


@salon_required
@require_permission(P_SALON_SETTINGS)
@require_http_methods(["GET", "POST"])
def salon_settings(request):
    salon = request.salon
    settings_obj = salon.settings
    profile_form = SalonProfileForm(instance=salon)
    retention_form = SalonRetentionSettingsForm(instance=settings_obj)
    hours_rows = ow.salon_hours_grid(salon)
    hours_errors = []
    active_tab = request.GET.get("tab", "profile")
    if active_tab not in {"profile", "hours", "rules", "booking"}:
        active_tab = "profile"

    if request.method == "POST":
        form_kind = request.POST.get("form_kind", "profile")

        if form_kind == "clear_logo":
            if salon.logo:
                salon.logo = None
                salon.save(update_fields=["logo", "updated_at"])
            messages.success(request, "لوگو حذف شد.")
            return redirect("salons_settings:home")

        if form_kind == "hours":
            active_tab = "hours"
            rows, hours_errors = ow.parse_work_hours_post(request.POST)
            if hours_errors:
                messages.error(request, "لطفاً ساعات کاری را اصلاح کنید.")
            else:
                ow.save_salon_work_hours(salon, rows)
                messages.success(request, "ساعات فعالیت ذخیره شد.")
                return redirect(reverse("salons_settings:home") + "?tab=hours")

        if form_kind == "retention":
            active_tab = "rules"
            retention_form = SalonRetentionSettingsForm(request.POST, instance=settings_obj)
            if retention_form.is_valid():
                retention_form.save()
                messages.success(request, "قوانین رزرو و پیگیری ذخیره شد.")
                return redirect(reverse("salons_settings:home") + "?tab=rules")

        if form_kind == "profile":
            active_tab = "profile"
            profile_form = SalonProfileForm(request.POST, request.FILES, instance=salon)
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "اطلاعات سالن ذخیره شد.")
                return redirect("salons_settings:home")
            messages.error(request, "تغییرات ذخیره نشد. خطاهای فرم را بررسی کنید؛ وضعیت رزرو آنلاین تغییری نکرده است.")

    public_url = request.build_absolute_uri(reverse("salons_public:landing", kwargs={"slug": salon.slug}))
    booking_url = request.build_absolute_uri(reverse("salons_public:booking_start", kwargs={"slug": salon.slug}))

    return render(
        request,
        "settings/salon.html",
        {
            "salon": salon,
            "active_tab": active_tab,
            "profile_form": profile_form,
            "retention_form": retention_form,
            "hours_rows": hours_rows,
            "hours_errors": hours_errors,
            "public_url": public_url,
            "booking_url": booking_url,
            "business_type_label": salon.get_business_type_display(),
        },
    )


@salon_required
@require_permission(P_SALON_SETTINGS)
@require_http_methods(["GET"])
def salon_booking_qr(request):
    """Generate a private-to-owner QR image without leaking the booking URL to a third party."""
    booking_url = request.build_absolute_uri(
        reverse("salons_public:booking_start", kwargs={"slug": request.salon.slug})
    )
    qr = qrcode.QRCode(box_size=8, border=3, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(booking_url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    output = BytesIO()
    image.save(output, format="PNG")
    response = HttpResponse(output.getvalue(), content_type="image/png")
    response["Content-Disposition"] = 'inline; filename="salon-booking-qr.png"'
    response["Cache-Control"] = "private, no-store"
    return response
