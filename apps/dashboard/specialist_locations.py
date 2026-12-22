from django import forms
from django.core.exceptions import ValidationError
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render

from apps.salons.models import SalonMembership
from apps.staff.collaboration import (
    accept_guest_identity, decline_guest_identity, end_guest_identity, deactivate_personal_location,
    personal_locations, save_personal_location,
)
from apps.staff.models import SpecialistGuestLink, SpecialistLocation


class LocationForm(forms.Form):
    name = forms.CharField(label="نام محل فعالیت", max_length=120)
    kind = forms.ChoiceField(label="نوع فعالیت", choices=SpecialistLocation.Kind.choices)
    address = forms.CharField(label="نشانی", required=False, max_length=1000)
    travel_minutes = forms.IntegerField(label="زمان رفت‌وآمد (دقیقه)", min_value=0, max_value=1440, initial=0)


def render_locations(request, profile):
    actor = request.user
    form = LocationForm()
    error = ""
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "save":
                form = LocationForm(request.POST)
                if form.is_valid():
                    raw = request.POST.get("location_id")
                    save_personal_location(actor=actor, location_id=int(raw) if raw else None, **form.cleaned_data)
                    return redirect("independent_specialist_section" if profile is None else "dashboard:specialist_section", section="locations")
            elif action == "deactivate":
                deactivate_personal_location(actor=actor, location_id=int(request.POST.get("location_id", "")))
                return redirect("independent_specialist_section" if profile is None else "dashboard:specialist_section", section="locations")
            elif action == "accept":
                accept_guest_identity(actor=actor, link_id=int(request.POST.get("link_id", "")))
                return redirect("independent_specialist_section" if profile is None else "dashboard:specialist_section", section="locations")
            elif action == "end_guest":
                end_guest_identity(actor=actor, link_id=int(request.POST.get("link_id", "")))
                return redirect("independent_specialist_section" if profile is None else "dashboard:specialist_section", section="locations")
            elif action == "decline":
                decline_guest_identity(actor=actor, link_id=int(request.POST.get("link_id", "")))
                return redirect("independent_specialist_section" if profile is None else "dashboard:specialist_section", section="locations")
            else:
                error = "عملیات معتبر نیست."
        except (ValueError, ValidationError) as exc:
            error = "اطلاعات معتبر نیست." if isinstance(exc, ValueError) else " ".join(exc.messages)
    locations = personal_locations(actor=actor).filter(is_active=True)
    edit_id = request.GET.get("edit")
    editing = None
    if edit_id and edit_id.isdecimal() and len(edit_id) <= 18:
        editing = locations.filter(pk=int(edit_id)).first()
        if editing and request.method == "GET":
            form = LocationForm(initial={field: getattr(editing, field) for field in form.fields})
    memberships = SalonMembership.objects.filter(
        user=actor, is_active=True, salon__is_active=True,
        staff_profile__is_active=True, staff_profile__is_deleted=False,
    ).select_related("salon")
    links = SpecialistGuestLink.objects.filter(
        user=actor, revoked_at__isnull=True, salon_accepted_at__isnull=False,
        guest__is_active=True, guest__salon__is_active=True,
    ).select_related("guest__salon")
    collaboration_counts = {
        "official": memberships.count(),
        "guest_active": links.filter(specialist_accepted_at__isnull=False).count(),
        "guest_pending": links.filter(specialist_accepted_at__isnull=True).count(),
    }
    return render(request, "dashboard/specialist_locations.html", {
        "specialist_layout": "layouts/independent_specialist.html" if profile is None else "layouts/app_shell.html", "profile": profile, "form": form, "error": error, "editing": editing,
        "locations": locations,
        "memberships": memberships, "links": links,
        "collaboration_counts": collaboration_counts,
    })
