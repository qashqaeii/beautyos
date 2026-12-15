from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.core.paginator import Paginator
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django.db.models import Q, Count, Exists, OuterRef, F, Value
from django.db.models.functions import Replace
from apps.core.widgets import JalaliDateWidget
from apps.salons.models import Salon, SalonMembership
from apps.dashboard.models import ReceptionLead
from apps.core.utils.phone import normalize_iran_mobile
from apps.customers.models import Customer
from apps.services.models import Service
from apps.appointments.models import Appointment
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_CUSTOMER_VIEW, P_CUSTOMER_CREATE, P_CUSTOMER_UPDATE, P_APPOINTMENT_VIEW, has_permission, require_permission


class LeadForm(forms.ModelForm):
    class Meta:
        model = ReceptionLead
        fields = ["name", "phone", "contact_handle", "source", "requested_service", "notes", "follow_up_on", "follow_up_time", "event_date", "budget_toman", "quoted_price_toman", "responsible_member", "close_reason"]
        labels = {"name":"نام متقاضی","phone":"موبایل","contact_handle":"شناسه ارتباطی","source":"کانال جذب","requested_service":"خدمت درخواستی","notes":"یادداشت و استعلام","follow_up_on":"تاریخ پیگیری","follow_up_time":"ساعت پیگیری"}
        widgets = {"follow_up_on": JalaliDateWidget(attrs={"portal_target": "#lead-form"}), "notes": forms.Textarea(attrs={"rows":2, "placeholder":"توضیح کوتاه درخواست"}), "follow_up_time": forms.TimeInput(format="%H:%M", attrs={"type":"time", "step":"60"})}

    def __init__(self, *args, salon=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["event_date"].label = "تاریخ مراسم (در صورت نیاز)"
        self.fields["event_date"].widget = JalaliDateWidget(attrs={"portal_target": "#lead-form"})
        self.fields["budget_toman"].label = "بودجه مشتری (تومان)"
        self.fields["quoted_price_toman"].label = "قیمت پیشنهادی (تومان)"
        self.fields["responsible_member"].label = "مسئول پیگیری"
        self.fields["responsible_member"].queryset = SalonMembership.objects.filter(salon=salon, is_active=True, role__in=[SalonMembership.Role.OWNER, SalonMembership.Role.MANAGER, SalonMembership.Role.RECEPTIONIST]).select_related("user") if salon else SalonMembership.objects.none()
        self.fields["responsible_member"].label_from_instance = lambda m: str(m.user)
        self.fields["close_reason"].label = "دلیل مختومه شدن"
        self.fields["close_reason"].widget = forms.HiddenInput()
        for key in ("budget_toman", "quoted_price_toman"):
            self.fields[key].widget.attrs.update({"inputmode": "numeric", "min": 0, "step": 1})
        self.fields["source"].choices = [("", "انتخاب کانال جذب")] + list(ReceptionLead.Source.choices)
        self.fields["requested_service"].widget.attrs.update({"list":"lead-service-options", "placeholder":"انتخاب خدمت یا ورود درخواست متفرقه", "autocomplete":"off"})
        self.fields["phone"].widget.attrs.update({"placeholder":"09xxxxxxxxx", "inputmode":"tel", "dir":"ltr"})
        self.fields["contact_handle"].widget.attrs["placeholder"] = "شناسه شبکه اجتماعی یا راه ارتباطی"
        self.service_names = list(Service.scoped(salon).filter(is_active=True).order_by("name").values_list("name", flat=True).distinct()) if salon else []
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"
            field.widget.attrs["autocomplete"] = "off"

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
        if data.get("follow_up_time") and not data.get("follow_up_on"):
            self.add_error("follow_up_on", "برای تعیین ساعت، تاریخ پیگیری را نیز انتخاب کنید.")
        return data


@salon_required
@require_permission(P_CUSTOMER_VIEW)
@require_permission(P_CUSTOMER_CREATE)
@require_permission(P_CUSTOMER_UPDATE)
@require_http_methods(["GET", "POST"])
def leads(request):
    scoped = ReceptionLead.scoped(request.salon)
    form = LeadForm(salon=request.salon)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            form = LeadForm(request.POST, salon=request.salon)
            if form.is_valid():
                lead = form.save(commit=False)
                lead.salon = request.salon
                if not lead.responsible_member_id:
                    lead.responsible_member = request.membership
                lead.save()
                messages.success(request, "متقاضی ثبت شد.")
                return redirect("dashboard:reception_leads")
        elif action in ("stage", "edit", "link", "followup"):
            raw = request.POST.get("lead_id", "")
            pk = int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 18 else 0
            with transaction.atomic():
                # Serialize attribution changes so one appointment cannot count twice.
                Salon.objects.select_for_update().get(pk=request.salon.pk)
                lead = get_object_or_404(scoped.select_for_update(), pk=pk)
                if action == "edit":
                    form = LeadForm(request.POST, instance=lead, salon=request.salon)
                    if lead.status == ReceptionLead.Status.BOOKED:
                        messages.error(request, "متقاضی دارای رزرو قابل ویرایش نیست.")
                    elif form.is_valid():
                        form.save()
                        messages.success(request, "اطلاعات متقاضی به‌روز شد.")
                    else:
                        return _render(request, scoped, form, editing=lead)
                elif action == "followup":
                    note = request.POST.get("followup_note", "").strip()
                    if not note or len(note) > 1000:
                        messages.error(request, "متن پیگیری را بین ۱ تا ۱۰۰۰ نویسه وارد کنید.")
                    else:
                        lead.followup_history = [*lead.followup_history, {"at": timezone.now().isoformat(), "actor": str(request.user), "note": note}]
                        lead.save(update_fields=["followup_history", "updated_at"])
                        messages.success(request, "پیگیری ثبت شد.")
                elif action == "link":
                    raw_appt = request.POST.get("appointment_id", "")
                    appt_pk = int(raw_appt) if raw_appt.isascii() and raw_appt.isdigit() and len(raw_appt) <= 18 else 0
                    appt = eligible_appointments(request.salon, lead).filter(pk=appt_pk).first() if has_permission(request.membership, P_APPOINTMENT_VIEW) else None
                    if lead.status == ReceptionLead.Status.BOOKED or not appt:
                        messages.error(request, "نوبت انتخاب‌شده معتبر نیست یا قبلاً به درخواستی متصل شده است.")
                    else:
                        lead.status = ReceptionLead.Status.BOOKED
                        lead.appointment_id_ref = appt.pk
                        lead.save(update_fields=["status","appointment_id_ref","updated_at"])
                        messages.success(request, "درخواست به نوبت انتخاب‌شده متصل شد.")
                else:
                    stage = request.POST.get("stage")
                    if stage in [ReceptionLead.Status.NEW, ReceptionLead.Status.CONSULTED, ReceptionLead.Status.QUOTED, ReceptionLead.Status.CLOSED] and lead.status != ReceptionLead.Status.BOOKED:
                        reason = request.POST.get("close_reason", "").strip()[:500]
                        if stage == ReceptionLead.Status.CLOSED and not reason:
                            messages.error(request, "دلیل مختومه شدن را وارد کنید.")
                        else:
                            lead.status = stage
                            lead.close_reason = reason if stage == ReceptionLead.Status.CLOSED else ""
                            lead.save(update_fields=["status", "close_reason", "updated_at"])
                    else:
                        messages.error(request, "برای ثبت وضعیت رزروشده، نوبت مشخص را انتخاب کنید.")
            return redirect("dashboard:reception_leads")
    editing = None
    raw = request.GET.get("edit", "")
    if raw.isascii() and raw.isdigit() and len(raw) <= 18:
        editing = scoped.exclude(status=ReceptionLead.Status.BOOKED).filter(pk=int(raw)).first()
        if editing:
            form = LeadForm(instance=editing, salon=request.salon)
    return _render(request, scoped, form, editing=editing)


def eligible_appointments(salon, lead):
    qs = Appointment.scoped(salon).none()
    if not lead.phone:
        return qs
    attributed = ReceptionLead.scoped(salon).filter(appointment_id_ref__isnull=False).values("appointment_id_ref")
    return Appointment.scoped(salon).filter(customer__phone=lead.phone, customer__salon=salon,
        customer__is_deleted=False, created_at__gte=lead.created_at,
        status__in=[Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED]
    ).exclude(pk__in=attributed).select_related("service", "staff").order_by("-created_at", "-pk")


def _render(request, scoped, form, editing=None):
    q = request.GET.get("q", "").strip()[:100]
    stage = request.GET.get("stage", "")
    rows = scoped
    if q:
        replacements = (("ي","ی"),("ى","ی"),("ك","ک"),("‌",""),(" ","")) + tuple(zip("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
        def normalized(field):
            expr = F(field)
            for old, new in replacements:
                expr = Replace(expr, Value(old), Value(new))
            return expr
        rows = rows.alias(search_name=normalized("name"), search_phone=normalized("phone"), search_handle=normalized("contact_handle"), search_service=normalized("requested_service"))
        for word in q.replace("‌"," ").split()[:8]:
            for old, new in replacements:
                word = word.replace(old, new)
            if word:
                rows = rows.filter(Q(search_name__icontains=word)|Q(search_phone__icontains=word)|Q(search_handle__icontains=word)|Q(search_service__icontains=word))
    if stage in ReceptionLead.Status.values:
        rows = rows.filter(status=stage)
    source = request.GET.get("source", "")
    if source in ReceptionLead.Source.values:
        rows = rows.filter(source=source)
    else:
        source = ""
    active = scoped.exclude(status__in=[ReceptionLead.Status.BOOKED, ReceptionLead.Status.CLOSED])
    due = active.filter(follow_up_on__lte=timezone.localdate())
    due_only = request.GET.get("due") == "1"
    if due_only:
        rows = rows.filter(pk__in=due.values("pk"))
    view = "board" if request.GET.get("view") == "board" else "table"
    page = Paginator(rows.select_related("responsible_member__user").order_by("-created_at","-pk"), 20).get_page(request.GET.get("page"))
    counts = dict(scoped.values("status").annotate(n=Count("pk")).values_list("status","n"))
    can_view = has_permission(request.membership, P_APPOINTMENT_VIEW)
    rows = [{"lead": lead, "appointments": list(eligible_appointments(request.salon, lead)[:5]) if can_view and lead.status != ReceptionLead.Status.BOOKED else []} for lead in page]
    analytics = []
    conversion = None
    if request.membership.role in (SalonMembership.Role.OWNER, SalonMembership.Role.MANAGER) and can_view:
        valid = Appointment.scoped(request.salon).filter(pk=OuterRef("appointment_id_ref"),
            status__in=[Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED])
        grouped = scoped.annotate(valid_booking=Exists(valid)).values("source").annotate(
            total=Count("pk"), converted=Count("appointment_id_ref", distinct=True, filter=Q(valid_booking=True, status=ReceptionLead.Status.BOOKED)))
        total = scoped.count()
        converted = scoped.annotate(valid_booking=Exists(valid)).filter(valid_booking=True, status=ReceptionLead.Status.BOOKED).values("appointment_id_ref").distinct().count()
        conversion = round(100 * converted / total, 1) if total else None
        labels = dict(ReceptionLead.Source.choices)
        analytics = [{"source": labels.get(row["source"], row["source"]), "total": row["total"],
            "converted": row["converted"], "rate": round(100 * row["converted"] / row["total"], 1)} for row in grouped]
    columns = [{"key": key, "label": label, "rows": [row for row in rows if row["lead"].status == key]} for key, label in ReceptionLead.Status.choices]
    return render(request,"dashboard/reception_leads.html",{"form":form,"editing":editing,"columns":columns,"view":view,"due_only":due_only,"due_count":due.count(),"active_count":active.count(),"today":timezone.localdate(),"page":page,"rows":rows,"analytics":analytics,"q":q,"stage":stage,"stages":ReceptionLead.Status.choices,"source":source,"sources":ReceptionLead.Source.choices,"conversion":conversion,"summary":[{"key":key,"label":label,"count":counts.get(key,0)} for key,label in ReceptionLead.Status.choices]})
