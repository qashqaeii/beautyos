from datetime import datetime, timedelta
from django import forms
from apps.core.widgets import JalaliDateWidget
from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from apps.waitlist.models import WaitlistEntry
from apps.waitlist.booking import suggested_slots, book_entry, SchedulingError
from apps.customers.models import Customer
from apps.services.models import Service
from apps.staff.models import StaffProfile
from apps.salons.permissions_policy import P_APPOINTMENT_CREATE, has_permission
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.appointments.services.confirmation import (
    AppointmentConfirmError,
    confirm_pending_appointment,
    pending_confirmation_queue,
)
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_APPOINTMENT_UPDATE, P_WAITLIST_MANAGE, require_permission


@salon_required
@require_permission(P_WAITLIST_MANAGE)
@require_http_methods(['GET', 'POST'])
def queue(request):
    salon = request.salon
    today = timezone.localdate()
    form = WaitlistForm(salon=salon)
    if request.method == "POST":
        form = WaitlistForm(request.POST, salon=salon)
        if form.is_valid():
            with transaction.atomic():
                customer = Customer.scoped(salon).select_for_update().get(pk=form.cleaned_data["customer"].pk)
                entry = form.save(commit=False)
                entry.salon = salon
                if customer.is_deleted:
                    form.add_error("customer", "مشتری آرشیو شده است.")
                elif WaitlistEntry.scoped(salon).filter(customer=customer, service=entry.service, status=WaitlistEntry.Status.OPEN).exists():
                    form.add_error(None, "درخواست فعال برای این مشتری و خدمت وجود دارد.")
                else:
                    entry.save()
                    messages.success(request, "درخواست انتظار ثبت شد.")
                    return redirect("waitlist:queue")
    appointments = list(pending_confirmation_queue(salon))
    entries = WaitlistEntry.scoped(salon).filter(status=WaitlistEntry.Status.OPEN, customer__salon=salon, service__salon=salon, customer__is_deleted=False).select_related("customer","service","preferred_staff").order_by("-priority","created_at","pk")
    total_count = entries.count()
    query = (request.GET.get("q") or "").strip()[:100]
    if query:
        entries = entries.filter(Q(customer__full_name__icontains=query) | Q(service__name__icontains=query) | Q(customer__phone__icontains=query))
    page = Paginator(entries, 8).get_page(request.GET.get("page"))
    can_book = has_permission(request.membership, P_APPOINTMENT_CREATE)
    rows = [{"entry": entry, "slots": suggested_slots(salon, entry, today, timezone.now()) if can_book else []} for entry in page]
    return render(
        request,
        "waitlist/queue.html",
        {
            "appointments": appointments,
            "queue_count": len(appointments),
            "form": form, "rows": rows, "page": page, "can_book": can_book,
            "total_count": total_count, "query": query,
            "page_available": sum(bool(row["slots"]) for row in rows) if can_book else None,
            "page_unavailable": sum(not row["slots"] for row in rows) if can_book else None,
            "can_confirm": has_permission(request.membership, P_APPOINTMENT_UPDATE),
            "active_tab": "pending" if request.GET.get("tab") == "pending" and not form.is_bound else "waiting",
        },
    )


@salon_required
@require_permission(P_WAITLIST_MANAGE)
@require_permission(P_APPOINTMENT_UPDATE)
@require_POST
def confirm_appointment(request, pk):
    try:
        _appt, confirmed = confirm_pending_appointment(salon=request.salon, appointment_id=pk)
    except AppointmentConfirmError as exc:
        messages.error(request, str(exc))
        return redirect("waitlist:queue")
    if confirmed:
        messages.success(request, "نوبت تأیید شد.")
    else:
        messages.info(request, "این نوبت قبلاً تأیید شده است.")
    return redirect(reverse("waitlist:queue") + "?tab=pending")


class WaitlistForm(forms.ModelForm):
    class Meta:
        model = WaitlistEntry
        fields = ["customer", "service", "preferred_staff", "preferred_date", "preferred_time", "time_note", "priority"]
        labels = {"customer":"مشتری","service":"خدمت","preferred_staff":"متخصص دلخواه","preferred_date":"تاریخ ترجیحی","preferred_time":"ساعت شروع ترجیحی","time_note":"توضیحات","priority":"اولویت"}
        widgets = {"preferred_date": JalaliDateWidget(attrs={"portal_target": "#wl-new"}), "preferred_time": forms.TimeInput(format="%H:%M", attrs={"type":"time", "step":60}), "priority": forms.NumberInput(attrs={"min":1,"max":10})}

    def __init__(self, *args, salon, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = Customer.scoped(salon).filter(is_deleted=False).order_by("full_name","pk")
        self.fields["service"].queryset = Service.scoped(salon).filter(is_active=True,is_deleted=False)
        self.fields["preferred_staff"].queryset = StaffProfile.scoped(salon).filter(is_active=True,is_deleted=False,is_bookable=True)
        self.fields["customer"].empty_label = "انتخاب مشتری"
        self.fields["service"].empty_label = "انتخاب خدمت"
        self.fields["preferred_staff"].empty_label = "بدون محدودیت متخصص"
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"

    def clean(self):
        data = super().clean()
        day = data.get("preferred_date")
        today = timezone.localdate()
        if day and not today <= day <= today + timedelta(days=30):
            self.add_error("preferred_date", "تاریخ باید از امروز تا ۳۰ روز آینده باشد.")
        priority = data.get("priority")
        if priority is not None and not 1 <= priority <= 10:
            self.add_error("priority", "اولویت باید بین ۱ تا ۱۰ باشد.")
        staff, service = data.get("preferred_staff"), data.get("service")
        if staff and service and not staff.services.filter(pk=service.pk).exists():
            self.add_error("preferred_staff", "متخصص این خدمت را ارائه نمی‌دهد.")
        return data


@salon_required
@require_permission(P_WAITLIST_MANAGE)
@require_permission(P_APPOINTMENT_CREATE)
@require_POST
def book(request, pk, staff_id):
    try:
        start = datetime.fromisoformat(request.POST.get("start", ""))
        appt = book_entry(salon=request.salon, entry_id=pk, staff_id=staff_id, start=start, actor=request.user)
    except (ValueError, OverflowError, ObjectDoesNotExist):
        messages.error(request, "اطلاعات درخواست یا زمان رزرو معتبر نیست.")
    except SchedulingError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "نوبت از لیست انتظار ثبت شد.")
        return redirect("appointments:detail", pk=appt.pk)
    return redirect("waitlist:queue")


@salon_required
@require_permission(P_WAITLIST_MANAGE)
@require_POST
def close(request, pk):
    entry = get_object_or_404(WaitlistEntry.scoped(request.salon), pk=pk)
    WaitlistEntry.scoped(request.salon).filter(pk=entry.pk, status=WaitlistEntry.Status.OPEN, appointment__isnull=True).update(status=WaitlistEntry.Status.CLOSED, updated_at=timezone.now())
    return redirect("waitlist:queue")
