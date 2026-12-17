from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from apps.salons.decorators import salon_required
from apps.salons.entitlements import entitlements_for
from apps.salons.models import Salon, SalonMembership
from apps.staff.guest_forms import GuestForm, GuestVisitForm
from apps.staff.models import GuestProvider, GuestVisit


@salon_required
@require_http_methods(["GET", "POST"])
def guests(request):
    salon = request.salon
    if request.membership.role != SalonMembership.Role.OWNER or not entitlements_for(salon).is_solo:
        raise PermissionDenied
    action = request.POST.get("action")
    guest_form = GuestForm(request.POST if action == "guest" else None, salon=salon)
    visit_form = GuestVisitForm(request.POST if action == "visit" else None, salon=salon)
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
                if guest.visits.filter(salon=salon, cancelled=False, day__gte=timezone.localdate()).exists():
                    messages.error(request, "ابتدا حضورهای آینده را لغو کنید.")
                else:
                    guest.is_active = False
                    guest.save(update_fields=["is_active", "updated_at"])
                    from apps.staff.models import StaffProfile
                    StaffProfile.scoped(salon).filter(guest=guest).update(is_active=False, is_bookable=False)
                return redirect("staff:guests")
    return render(request, "staff/guests.html", {
        "guest_form": guest_form, "visit_form": visit_form,
        "guest_page": Paginator(GuestProvider.scoped(salon).prefetch_related("services"), 12).get_page(request.GET.get("page")),
        "visit_page": Paginator(GuestVisit.scoped(salon).select_related("guest"), 12).get_page(request.GET.get("visits")),
        "today": timezone.localdate(),
        "guest_open": guest_form.is_bound or request.GET.get("add") == "1", "visit_open": visit_form.is_bound,
    })
