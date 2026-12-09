from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.core.paginator import Paginator
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.db.models import Q, Count
from apps.dashboard.models import ReceptionLead
from apps.core.utils.phone import normalize_iran_mobile
from apps.customers.models import Customer
from apps.appointments.models import Appointment
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_CUSTOMER_VIEW, P_CUSTOMER_CREATE, P_CUSTOMER_UPDATE, require_permission


class LeadForm(forms.ModelForm):
    class Meta:
        model = ReceptionLead
        fields = ["name", "phone", "contact_handle", "source", "requested_service", "notes", "follow_up_on"]
        labels = {"name":"نام متقاضی","phone":"موبایل","contact_handle":"شناسه ارتباطی","source":"کانال جذب","requested_service":"خدمت درخواستی","notes":"یادداشت و استعلام","follow_up_on":"تاریخ پیگیری"}
        widgets = {"follow_up_on": forms.DateInput(attrs={"type":"date"}), "notes": forms.Textarea(attrs={"rows":3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"

    def clean_phone(self):
        value = self.cleaned_data["phone"]
        if not value:
            return ""
        try:
            return normalize_iran_mobile(value)
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc

    def clean(self):
        data = super().clean()
        if not data.get("phone") and not data.get("contact_handle"):
            raise forms.ValidationError("شماره موبایل یا شناسه ارتباطی را وارد کنید.")
        return data


@salon_required
@require_permission(P_CUSTOMER_VIEW)
@require_permission(P_CUSTOMER_CREATE)
@require_permission(P_CUSTOMER_UPDATE)
@require_http_methods(["GET", "POST"])
def leads(request):
    scoped = ReceptionLead.scoped(request.salon)
    form = LeadForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            form = LeadForm(request.POST)
            if form.is_valid():
                lead = form.save(commit=False)
                lead.salon = request.salon
                lead.save()
                messages.success(request, "درخواست ثبت شد.")
                return redirect("dashboard:reception_leads")
        elif action == "stage":
            with transaction.atomic():
                lead = get_object_or_404(scoped.select_for_update(), pk=request.POST.get("lead_id") if (request.POST.get("lead_id") or "").isascii() and (request.POST.get("lead_id") or "").isdigit() and len(request.POST.get("lead_id")) <= 18 else 0)
                stage = request.POST.get("stage")
                if stage in [ReceptionLead.Status.NEW, ReceptionLead.Status.CONSULTED, ReceptionLead.Status.QUOTED, ReceptionLead.Status.CLOSED] and lead.status != ReceptionLead.Status.BOOKED:
                    lead.status = stage
                    lead.save(update_fields=["status", "updated_at"])
                elif stage == ReceptionLead.Status.BOOKED and lead.phone and lead.status != ReceptionLead.Status.BOOKED:
                    appt = Appointment.scoped(request.salon).filter(customer__phone=lead.phone, customer__salon=request.salon, customer__is_deleted=False, created_at__gte=lead.created_at, status__in=[Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED]).order_by("-created_at","-pk").first()
                    if appt:
                        lead.status = stage
                        lead.appointment_id_ref = appt.pk
                        lead.save(update_fields=["status","appointment_id_ref","updated_at"])
                    else:
                        messages.error(request,"ابتدا برای شماره موبایل این متقاضی نوبت تأییدشده ثبت کنید.")
                else:
                    messages.error(request,"تغییر وضعیت معتبر نیست.")
            return redirect("dashboard:reception_leads")
    q = request.GET.get("q", "").strip()[:100]
    stage = request.GET.get("stage", "")
    rows = scoped
    if q:
        rows = rows.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(contact_handle__icontains=q))
    if stage in ReceptionLead.Status.values:
        rows = rows.filter(status=stage)
    page = Paginator(rows.order_by("-created_at","-pk"), 20).get_page(request.GET.get("page"))
    counts = dict(scoped.values("status").annotate(n=Count("pk")).values_list("status","n"))
    return render(request,"dashboard/reception_leads.html",{"form":form,"page":page,"q":q,"stage":stage,"stages":ReceptionLead.Status.choices,"summary":[{"label":label,"count":counts.get(key,0)} for key,label in ReceptionLead.Status.choices]})
