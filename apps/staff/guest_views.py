from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from apps.salons.decorators import salon_required
from apps.salons.entitlements import entitlements_for
from apps.salons.models import Salon, SalonMembership
from apps.staff.guest_forms import GuestForm, GuestVisitForm
from apps.staff.models import GuestProvider, GuestVisit, SpecialistGuestLink
from apps.staff.collaboration import invite_registered_guest, revoke_guest_identity_by_salon, guard_future_guest_bookings
from apps.staff.guest_booking import guest_booking_enabled, solo_booking_profiles


@salon_required
@require_http_methods(["GET", "POST"])
def guests(request):
    salon = request.salon
    if request.membership.role != SalonMembership.Role.OWNER or not entitlements_for(salon).is_solo:
        raise PermissionDenied
    action = request.POST.get("action")
    guest_form = GuestForm(request.POST if action == "guest" else None, salon=salon)
    visit_form = GuestVisitForm(request.POST if action == "visit" else None, salon=salon)
    if request.method == "POST" and action in ("invite_identity", "withdraw_identity", "end_identity"):
        # These services own the user -> salon lock order. Do not acquire
        # the salon lock first in the surrounding registry transaction.
        try:
            guest_id = int(request.POST.get("guest", ""))
            if not 0 < guest_id < 2**63:
                raise ValueError
            if action == "invite_identity":
                invite_registered_guest(
                    actor=request.user, salon=salon, guest_id=guest_id,
                    phone=request.POST.get("phone", ""),
                )
                messages.success(request, "درخواست همکاری ثبت شد؛ تأیید متخصص لازم است.")
            else:
                revoke_guest_identity_by_salon(
                    actor=request.user, salon=salon, guest_id=guest_id,
                    pending_only=action == "withdraw_identity",
                )
                messages.success(request, "وضعیت همکاری به‌روزرسانی شد.")
        except ValueError:
            messages.error(request, "شناسه همکار معتبر نیست.")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        return redirect("staff:guests")
    if request.method == "POST":
        with transaction.atomic():
            Salon.objects.select_for_update().get(pk=salon.pk)
            if not entitlements_for(salon).is_solo:
                raise PermissionDenied
            if action == "guest" and guest_form.is_valid():
                guest = guest_form.save(commit=False)
                guest.salon = salon
                guest.save()
                guest_form.save_m2m()
                from apps.staff.guest_booking import prepare_guest_profile
                prepare_guest_profile(salon=salon, guest_id=guest.pk)
                messages.success(request, "همکار مهمان ثبت شد.")
                return redirect("staff:guests")
            if action == "visit" and visit_form.is_valid():
                data = visit_form.cleaned_data
                guest = get_object_or_404(GuestProvider.scoped(salon), pk=data["guest"].pk, is_active=True)
                if GuestVisit.scoped(salon).filter(guest=guest, day=data["day"], cancelled=False,
                        start_time__lt=data["end_time"], end_time__gt=data["start_time"]).exists():
                    visit_form.add_error(None, "این بازه با حضور دیگری برای همین همکار تداخل دارد.")
                else:
                    from apps.staff.guest_booking import prepare_guest_profile
                    prepare_guest_profile(salon=salon, guest_id=guest.pk)
                    GuestVisit.objects.create(salon=salon, **data)
                    messages.success(request, "زمان حضور ثبت شد.")
                    return redirect("staff:guests")
            if action == "cancel":
                visit = get_object_or_404(GuestVisit.scoped(salon), pk=request.POST.get("visit"), day__gte=timezone.localdate())
                from apps.appointments.models import Appointment
                if visit.appointments.exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]).exists():
                    messages.error(request, "ابتدا نوبت‌های مرتبط با این حضور را تعیین تکلیف کنید.")
                    return redirect("staff:guests")
                if hasattr(visit, "obligation"):
                    messages.error(request, "حضور دارای سند مالی قابل لغو نیست.")
                    return redirect("staff:guests")
                visit.cancelled = True
                visit.save(update_fields=["cancelled", "updated_at"])
                return redirect("staff:guests")
            if action == "archive":
                guest = get_object_or_404(GuestProvider.scoped(salon), pk=request.POST.get("guest"))
                if SpecialistGuestLink.objects.filter(guest=guest, revoked_at__isnull=True).exists():
                    messages.error(request, "ابتدا دعوت را لغو کنید یا اتصال همکاری را پایان دهید.")
                    return redirect("staff:guests")
                try:
                    guard_future_guest_bookings(guest.pk)
                except ValidationError as exc:
                    messages.error(request, " ".join(exc.messages))
                    return redirect("staff:guests")
                if guest.visits.filter(salon=salon, cancelled=False, day__gte=timezone.localdate()).exists():
                    messages.error(request, "ابتدا حضورهای آینده را لغو کنید.")
                else:
                    guest.is_active = False
                    guest.save(update_fields=["is_active", "updated_at"])
                    from apps.staff.models import StaffProfile
                    StaffProfile.scoped(salon).filter(guest=guest).update(is_active=False, is_bookable=False)
                return redirect("staff:guests")
    today = timezone.localdate()
    guests_qs = GuestProvider.scoped(salon).select_related("specialist_link", "staff_profile").prefetch_related("services").order_by("-created_at")
    visits_qs = GuestVisit.scoped(salon).select_related("guest").order_by("-day", "-start_time")
    search = request.GET.get("q", "").strip()[:80]
    if search:
        guests_qs = guests_qs.filter(Q(name__icontains=search) | Q(specialty__icontains=search))
    guest_status = request.GET.get("status", "all")
    if guest_status == "active":
        guests_qs = guests_qs.filter(is_active=True)
    elif guest_status == "archived":
        guests_qs = guests_qs.filter(is_active=False)
    elif guest_status == "pending":
        guests_qs = guests_qs.filter(is_active=True, specialist_link__salon_accepted_at__isnull=False,
                                     specialist_link__specialist_accepted_at__isnull=True, specialist_link__revoked_at__isnull=True)
    elif guest_status == "linked":
        guests_qs = guests_qs.filter(is_active=True, specialist_link__salon_accepted_at__isnull=False,
                                     specialist_link__specialist_accepted_at__isnull=False, specialist_link__revoked_at__isnull=True)
    else:
        guest_status = "all"
    visit_status = request.GET.get("period", "upcoming")
    if visit_status == "today":
        visits_qs = visits_qs.filter(day=today, cancelled=False)
    elif visit_status == "upcoming":
        visits_qs = visits_qs.filter(day__gte=today, cancelled=False)
    elif visit_status == "past":
        visits_qs = visits_qs.filter(day__lt=today)
    elif visit_status == "cancelled":
        visits_qs = visits_qs.filter(cancelled=True)
    else:
        visit_status = "all"
    from apps.staff.views import _staff_list_context
    profile_context = _staff_list_context(request)
    from apps.staff.models import StaffWorkHours
    owner = profile_context["owner_work_profile"]
    hours = {h.weekday: h for h in owner.work_hours.filter(salon=salon)} if owner else {}
    owner_week = [{"label": label, "hours": hours.get(day)} for day, label in StaffWorkHours.Weekday.choices]
    return render(request, "staff/guests.html", {
        "owner_week": owner_week,
        "owner_work_profile": profile_context["owner_work_profile"],
        "can_activate_owner": profile_context["can_activate_owner"],
        "owner_directory": profile_context["directory_stats"],
        "guest_form": guest_form, "visit_form": visit_form,
        "guest_booking_released": guest_booking_enabled(),
        "bookable_guest_ids": set(solo_booking_profiles(salon, request.membership).exclude(guest__isnull=True).values_list("guest_id", flat=True)),
        "guest_page": Paginator(guests_qs, 12).get_page(request.GET.get("page")),
        "visit_page": Paginator(visits_qs, 12).get_page(request.GET.get("visits")),
        "today": today, "search": search, "guest_status": guest_status, "visit_status": visit_status,
        "guest_total": GuestProvider.scoped(salon).filter(is_active=True).count(),
        "guest_visits_total": GuestVisit.scoped(salon).count(),
        "guest_today": GuestVisit.scoped(salon).filter(day=today, cancelled=False, guest__is_active=True).count(),
        "guest_upcoming": GuestVisit.scoped(salon).filter(day__gt=today, cancelled=False, guest__is_active=True).count(),
        "guest_open": guest_form.is_bound or request.GET.get("add") == "1", "visit_open": visit_form.is_bound,
    })
