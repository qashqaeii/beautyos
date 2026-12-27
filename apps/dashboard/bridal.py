from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q, F, Value, Count, Sum, OuterRef, Subquery, BigIntegerField
from django.db.models.functions import Replace
from apps.core.utils.dates import jalali_month_bounds
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.core.fields import TomanAmountField
from apps.core.widgets import JalaliDateWidget
from apps.customers.models import Customer
from apps.dashboard.models import BridalCase, BridalPackage, ReceptionLead, BridalReceiptRequest, BridalServicePlan
from apps.finance.models import Payment
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions import require_role
from apps.services.models import Service


class BridalPackageForm(forms.ModelForm):
    price_toman = TomanAmountField(label="قیمت پکیج (تومان)", min_value=1, max_value=2**63-1)

    class Meta:
        model = BridalPackage
        fields = ["name", "tier", "services", "price_toman", "description", "is_active"]
        labels = {"name":"نام پکیج", "tier":"سطح پکیج", "services":"خدمات پکیج", "description":"توضیحات و شرایط", "is_active":"پکیج فعال باشد"}
        widgets = {"services":forms.CheckboxSelectMultiple, "description":forms.Textarea(attrs={"rows":3})}

    def __init__(self, *args, salon, **kwargs):
        super().__init__(*args, **kwargs)
        self.salon = salon
        available = Q(is_active=True, is_deleted=False)
        if self.instance.pk:
            available |= Q(pk__in=self.instance.services.values("pk"))
        self.fields["services"].queryset = Service.scoped(salon).filter(available)
        self.fields["services"].label_from_instance = lambda s: f"{s.name} — {s.price_toman:,} تومان"
        for field in self.fields.values():
            if not isinstance(field.widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
                field.widget.attrs.update({"class":"input-field","autocomplete":"off"})

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if BridalPackage.scoped(self.salon).filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("پکیجی با این نام وجود دارد.")
        return name


class BridalCaseForm(forms.ModelForm):
    agreed_price_toman = TomanAmountField(label="مبلغ توافقی (تومان)", min_value=0, max_value=2**63-1)
    planned_deposit_toman = TomanAmountField(label="بیعانه برنامه‌ریزی‌شده (تومان)", min_value=0, max_value=2**63-1, required=False)

    class Meta:
        model = BridalCase
        fields = ["customer", "lead", "package", "event_date", "ready_time", "consultation_date", "follow_up_on", "contract_reference", "contract_signed_on", "planned_deposit_toman", "deposit_due_on", "agreed_price_toman", "status", "notes"]
        labels = {"customer":"مشتری", "lead":"درخواست پذیرش مرتبط (اختیاری)", "package":"پکیج عروس", "event_date":"تاریخ مراسم", "ready_time":"ساعت آماده بودن", "planned_deposit_toman":"بیعانه مورد توافق (تومان)", "deposit_due_on":"سررسید بیعانه", "contract_reference":"شماره یا شناسه قرارداد", "contract_signed_on":"تاریخ امضای قرارداد", "consultation_date":"تاریخ مشاوره", "follow_up_on":"تاریخ پیگیری بعدی", "status":"مرحله پرونده", "notes":"یادداشت و سلیقه عروس"}
        widgets = {"event_date":JalaliDateWidget(attrs={"portal_target":"#bridal-editor"}), "consultation_date":JalaliDateWidget(attrs={"portal_target":"#bridal-editor"}), "follow_up_on":JalaliDateWidget(attrs={"portal_target":"#bridal-editor"}), "contract_signed_on":JalaliDateWidget(attrs={"portal_target":"#bridal-editor"}), "deposit_due_on":JalaliDateWidget(attrs={"portal_target":"#bridal-editor"}), "ready_time":forms.TimeInput(format="%H:%M", attrs={"type":"time"}), "notes":forms.Textarea(attrs={"rows":3})}

    def __init__(self, *args, salon, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = Customer.scoped(salon).filter(Q(is_deleted=False)|Q(pk=self.instance.customer_id))
        self.fields["customer"].label_from_instance = lambda c: f"{c.full_name} — {c.phone}"
        self.fields["package"].queryset = BridalPackage.scoped(salon).filter(Q(is_active=True)|Q(pk=self.instance.package_id))
        self.fields["lead"].queryset = ReceptionLead.scoped(salon).filter(Q(bridal_case__isnull=True)|Q(pk=self.instance.lead_id)).exclude(status=ReceptionLead.Status.CLOSED)
        self.fields["lead"].label_from_instance = lambda l: f"{l.name} — {l.requested_service}"
        self.fields["lead"].help_text = "برای اتصال پرونده به درخواست اولیه همین مشتری است؛ متخصص هر خدمت در برنامه خدمات مراسم انتخاب می‌شود."
        if self.instance.pk:
            self.fields["customer"].disabled = True
            self.fields["package"].disabled = True
            self.fields["lead"].disabled = True
        for field in self.fields.values():
            field.widget.attrs.update({"class":"input-field","autocomplete":"off"})

    def clean(self):
        data = super().clean()
        lead, customer = data.get("lead"), data.get("customer")
        if lead and customer and (not lead.phone or lead.phone != customer.phone):
            self.add_error("lead", "شماره موبایل متقاضی باید با مشتری یکسان باشد.")
        deposit = data.get("planned_deposit_toman") or 0
        agreed = data.get("agreed_price_toman")
        if agreed is not None and deposit > agreed:
            self.add_error("planned_deposit_toman", "بیعانه نمی‌تواند از مبلغ توافقی بیشتر باشد.")
        data["planned_deposit_toman"] = deposit
        return data


def _finishes_by_ready_time(end, ready_time):
    """A missing ready time is unrestricted; otherwise end is inclusive."""
    if ready_time is None:
        return True
    return timezone.localtime(end).time().replace(tzinfo=None) <= ready_time


def _snapshot(package):
    return {"name":package.name, "tier":package.tier, "tier_label":package.get_tier_display(), "price_toman":package.price_toman,
            "services":[{"id":s.pk,"name":s.name,"price_toman":s.price_toman,
                         "duration_minutes":s.duration_minutes} for s in package.services.filter(salon=package.salon).order_by("pk")]}


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["GET","POST"])
def workspace(request):
    salon = request.salon
    packages = BridalPackage.scoped(salon).prefetch_related("services")
    cases = BridalCase.scoped(salon).select_related("customer","package","lead")
    tab = request.GET.get("tab", "cases")
    if tab not in ("cases","packages","calendar"):
        tab = "cases"
    editor = request.GET.get("edit", "")
    obj = None
    form = None
    if editor in ("package","case"):
        raw = request.GET.get("id","")
        if raw:
            if not raw.isascii() or not raw.isdigit() or len(raw)>18:
                from django.http import Http404
                raise Http404
            obj = get_object_or_404(packages if editor=="package" else cases, pk=int(raw))
        form_type = BridalPackageForm if editor=="package" else BridalCaseForm
        initial = {}
        if editor=="case" and not obj:
            lead_id = request.GET.get("lead","")
            if lead_id.isascii() and lead_id.isdigit() and len(lead_id)<=18:
                lead = get_object_or_404(ReceptionLead.scoped(salon), pk=int(lead_id))
                customer = Customer.scoped(salon).filter(phone=lead.phone,is_deleted=False).first() if lead.phone else None
                initial = {"lead":lead,"customer":customer,"event_date":lead.event_date,"agreed_price_toman":lead.quoted_price_toman}
        form = form_type(request.POST if request.method=="POST" else None, instance=obj, initial=initial, salon=salon)
        if request.method=="POST" and form.is_valid():
            try:
                with transaction.atomic():
                    record = form.save(commit=False)
                    record.salon = salon
                    if editor=="case" and not obj:
                        record.package_snapshot = _snapshot(record.package)
                    record.save()
                    form.save_m2m()
            except IntegrityError:
                form.add_error(None,"این نام یا متقاضی قبلاً ثبت شده است.")
            else:
                messages.success(request,"اطلاعات ذخیره شد.")
                return redirect(reverse("dashboard:bridal")+"?tab="+("packages" if editor=="package" else "cases"))
    elif request.method=="POST":
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest("درخواست نامعتبر")
    active_cases = cases.exclude(status__in=[BridalCase.Status.COMPLETED, BridalCase.Status.CANCELLED])
    first, last = jalali_month_bounds(timezone.localdate())
    stats = {"active": active_cases.count(), "month": cases.filter(event_date__range=(first,last)).exclude(status=BridalCase.Status.CANCELLED).count(), "preparing": active_cases.filter(status=BridalCase.Status.PREPARING).count()}
    has_packages = packages.filter(is_active=True).exists()
    has_cases = cases.exists()
    has_customers = Customer.scoped(salon).filter(is_deleted=False).exists()
    display = request.GET.get("view", "card")
    if display not in ("card","table"):
        display = "card"
    q = request.GET.get("q","").strip()[:100]
    if q:
        replacements = (("ي","ی"),("ى","ی"),("ك","ک"),("‌",""),(" ","")) + tuple(zip("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
        def normalized(field):
            expr = F(field)
            for old, new in replacements:
                expr = Replace(expr, Value(old), Value(new))
            return expr
        packages = packages.alias(search_name=normalized("name"),search_service=normalized("services__name"))
        cases = cases.alias(search_name=normalized("customer__full_name"),search_phone=normalized("customer__phone"))
        for word in q.replace("‌"," ").split()[:8]:
            for old,new in replacements:
                word=word.replace(old,new)
            if word:
                packages=packages.filter(Q(search_name__icontains=word)|Q(search_service__icontains=word))
                cases=cases.filter(Q(search_name__icontains=word)|Q(search_phone__icontains=word))
        packages=packages.distinct()
    state = request.GET.get("state","")
    if tab=="packages" and state in ("active","inactive"):
        packages = packages.filter(is_active=state=="active")
    if tab!="packages" and state in BridalCase.Status.values:
        cases = cases.filter(status=state)
    if tab=="calendar":
        cases = cases.filter(event_date__gte=timezone.localdate()).exclude(status=BridalCase.Status.CANCELLED)
    if tab != "packages":
        from apps.finance.models import Refund
        receipts = Payment.scoped(salon).filter(bridal_case_id=OuterRef("pk"), status__in=[Payment.Status.PAID, Payment.Status.PARTIAL]).order_by().values("bridal_case_id").annotate(total=Sum("paid_amount_toman")).values("total")
        refunds = Refund.scoped(salon).filter(payment__bridal_case_id=OuterRef("pk"), payment__status__in=[Payment.Status.PAID, Payment.Status.PARTIAL]).order_by().values("payment__bridal_case_id").annotate(total=Sum("amount_toman")).values("total")
        cases = cases.annotate(received_gross_toman=Subquery(receipts, output_field=BigIntegerField()), refunded_toman=Subquery(refunds, output_field=BigIntegerField()))
    page = Paginator(packages if tab=="packages" else cases,12).get_page(request.GET.get("page"))
    from uuid import uuid4
    receipt_request_key = str(uuid4()) if editor=="case" and obj else ""
    from apps.staff.models import StaffProfile
    bridal_services = Service.scoped(salon).filter(pk__in=[s.get("id") for s in obj.package_snapshot.get("services", [])]) if editor=="case" and obj else []
    bridal_staff = StaffProfile.scoped(salon).all() if editor=="case" and obj else []
    service_plans = list(BridalServicePlan.scoped(salon).filter(case=obj).select_related("service", "staff", "appointment")) if editor=="case" and obj else []
    case_receipts = list(Payment.scoped(salon).filter(bridal_case=obj).prefetch_related("refunds").order_by("-created_at", "-pk")) if editor=="case" and obj else []
    available_receipts = Payment.scoped(salon).filter(customer_id=obj.customer_id, bridal_case__isnull=True, appointment__isnull=True, invoice__isnull=True, paid_amount_toman__gt=0, status__in=[Payment.Status.PAID, Payment.Status.PARTIAL]).order_by("-created_at")[:30] if editor=="case" and obj else []
    return render(request,"dashboard/bridal.html",{"bridal_services":bridal_services,"bridal_staff":bridal_staff,"service_plans":service_plans,"receipt_request_key":receipt_request_key,"case_receipts":case_receipts,"available_receipts":available_receipts,"tab":tab,"page":page,"q":q,"state":state,"statuses":BridalCase.Status.choices,"form":form,"editor":editor,"obj":obj,"stats":stats,"display":display,"has_packages":has_packages,"has_cases":has_cases,"has_customers":has_customers})


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def attach_receipt(request, pk):
    """Link an existing, unallocated receipt; never create a second financial event."""
    from django.http import HttpResponseBadRequest
    case = get_object_or_404(BridalCase.scoped(request.salon), pk=pk)
    raw = request.POST.get("payment_id", "")
    if not raw.isascii() or not raw.isdigit() or len(raw) > 18:
        return HttpResponseBadRequest("شناسه رسید نامعتبر است.")
    with transaction.atomic():
        payment = Payment.scoped(request.salon).select_for_update().filter(pk=int(raw)).first()
        if not payment or payment.customer_id != case.customer_id or payment.appointment_id or payment.invoice_id or payment.bridal_case_id not in (None, case.pk) or payment.status not in (Payment.Status.PAID, Payment.Status.PARTIAL) or payment.paid_amount_toman <= 0:
            return HttpResponseBadRequest("رسید قابل اتصال به این پرونده نیست.")
        payment.bridal_case = case
        payment.save(update_fields=["bridal_case"])
    messages.success(request, "رسید موجود به پرونده عروس متصل شد.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(case.pk))


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def receive_payment(request, pk):
    """Create exactly one real finance receipt for a bridal case per request key."""
    from uuid import UUID
    from django.http import HttpResponseBadRequest
    from django.db.models import Sum
    from apps.finance.models import Refund
    from apps.customers.services import refresh_customer_stats
    from apps.audit.models import AuditLog
    from apps.loyalty.automation import award_payment

    def invalid(message):
        return HttpResponseBadRequest(message)

    try:
        key = UUID(request.POST.get("request_key", ""))
        amount_raw = request.POST.get("amount_toman", "")
        if not amount_raw.isascii() or not amount_raw.isdigit() or len(amount_raw) > 18:
            return invalid("مبلغ نامعتبر است.")
        amount = int(amount_raw)
    except (ValueError, TypeError, AttributeError):
        return invalid("اطلاعات پرداخت معتبر نیست.")
    method = request.POST.get("method", "")
    kind = request.POST.get("kind", "")
    note = request.POST.get("note", "").strip()
    if amount <= 0 or amount > 2**63 - 1 or method not in Payment.Method.values or kind not in ("deposit", "installment") or len(note) > 500:
        return invalid("اطلاعات دریافت معتبر نیست.")
    with transaction.atomic():
        case = get_object_or_404(BridalCase.scoped(request.salon).select_for_update(), pk=pk)
        previous = BridalReceiptRequest.scoped(request.salon).filter(request_key=key).first()
        if previous:
            if previous.case_id != case.pk or previous.payment.paid_amount_toman != amount or previous.payment.method != method or previous.payment.is_deposit != (kind == "deposit") or previous.payment.notes != note:
                return invalid("شناسه درخواست قبلاً برای پرداخت دیگری استفاده شده است.")
            return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(case.pk))
        if case.status == BridalCase.Status.CANCELLED:
            return invalid("برای پرونده لغوشده دریافت ثبت نمی‌شود.")
        receipts = Payment.scoped(request.salon).filter(bridal_case=case, status__in=[Payment.Status.PAID, Payment.Status.PARTIAL])
        gross = receipts.aggregate(total=Sum("paid_amount_toman"))["total"] or 0
        refunded = Refund.scoped(request.salon).filter(payment__bridal_case=case, payment__status__in=[Payment.Status.PAID, Payment.Status.PARTIAL]).aggregate(total=Sum("amount_toman"))["total"] or 0
        if amount > max(case.agreed_price_toman - gross + refunded, 0):
            return invalid("مبلغ دریافت از مانده قرارداد بیشتر است.")
        payment = Payment.objects.create(salon=request.salon, customer=case.customer, bridal_case=case,
            total_amount_toman=amount, paid_amount_toman=amount, discount_toman=0,
            method=method, status=Payment.Status.PAID, is_deposit=(kind == "deposit"), notes=note)
        BridalReceiptRequest.objects.create(salon=request.salon, request_key=key, case=case, payment=payment)
        award_payment(payment)
        refresh_customer_stats(case.customer)
        AuditLog.objects.create(salon=request.salon, actor=request.user, action=AuditLog.Action.CREATE,
            entity_type="payment", entity_id=str(payment.pk), message="دریافت وجه پرونده عروس",
            metadata={"bridal_case_id":case.pk, "amount_toman":amount, "kind":kind})
    messages.success(request, "دریافت وجه در دفتر مالی سالن ثبت شد.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def add_service_plan(request, pk):
    """Save a draft bridal service slot, rejecting currently occupied specialist time."""
    from django.http import HttpResponseBadRequest
    from apps.appointments.services.scheduling import staff_is_available, has_overlap, SchedulingError
    from apps.staff.models import StaffProfile
    from django.utils.dateparse import parse_datetime
    case = get_object_or_404(BridalCase.scoped(request.salon), pk=pk)
    service_raw, staff_raw = request.POST.get("service_id", ""), request.POST.get("staff_id", "")
    if not all(x.isascii() and x.isdigit() and 0 < len(x) <= 18 for x in (service_raw, staff_raw)):
        return HttpResponseBadRequest("خدمت یا متخصص نامعتبر است.")
    service = Service.scoped(request.salon).filter(pk=int(service_raw)).first()
    staff = StaffProfile.scoped(request.salon).filter(pk=int(staff_raw)).first()
    start = parse_datetime(request.POST.get("start_at", ""))
    end = parse_datetime(request.POST.get("end_at", ""))
    if not service or not staff or not start or not end:
        return HttpResponseBadRequest("اطلاعات برنامه معتبر نیست.")
    if timezone.is_naive(start):
        start = timezone.make_aware(start, timezone.get_current_timezone())
    if timezone.is_naive(end):
        end = timezone.make_aware(end, timezone.get_current_timezone())
    if start >= end or start < timezone.now() or timezone.localtime(start).date() != case.event_date or timezone.localtime(end).date() != case.event_date or case.status == BridalCase.Status.CANCELLED:
        return HttpResponseBadRequest("زمان برنامه با تاریخ مراسم مطابقت ندارد.")
    if not _finishes_by_ready_time(end, case.ready_time):
        return HttpResponseBadRequest("پایان خدمت نباید بعد از ساعت آماده‌بودن عروس باشد.")
    if not service.is_active or service.is_deleted or not staff.services.filter(pk=service.pk).exists() or (end - start).total_seconds() != service.duration_minutes * 60:
        return HttpResponseBadRequest("متخصص یا مدت خدمت با تنظیمات سالن مطابقت ندارد.")
    if str(service.pk) not in {str(s.get("id")) for s in case.package_snapshot.get("services", [])}:
        return HttpResponseBadRequest("خدمت جزو پکیج توافق‌شده نیست.")
    with transaction.atomic():
        # Serialise draft additions for the salon; calendar reservations must still
        # revalidate availability when they are actually created.
        from apps.salons.models import Salon
        Salon.objects.select_for_update().get(pk=request.salon.pk)
        try:
            staff_is_available(staff, start, end)
        except SchedulingError as exc:
            return HttpResponseBadRequest(str(exc))
        busy = has_overlap(request.salon, staff.pk, start, end)
        planned = BridalServicePlan.scoped(request.salon).filter(staff=staff, appointment__isnull=True, start_at__lt=end, end_at__gt=start).exists()
        if busy or planned:
            return HttpResponseBadRequest("این متخصص در بازه انتخاب‌شده برنامه یا نوبت دیگری دارد.")
        BridalServicePlan.objects.create(salon=request.salon, case=case, service=service, staff=staff, start_at=start, end_at=end)
    messages.success(request, "برنامه پیشنهادی خدمت ثبت شد؛ برای قطعی‌شدن باید در تقویم رزرو شود.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def remove_service_plan(request, pk, plan_id):
    """Remove a draft only; confirmed appointments are never deleted here."""
    case = get_object_or_404(BridalCase.scoped(request.salon), pk=pk)
    with transaction.atomic():
        plan = get_object_or_404(BridalServicePlan.scoped(request.salon).select_for_update(), pk=plan_id, case=case)
        if plan.appointment_id:
            from django.http import HttpResponseBadRequest
            return HttpResponseBadRequest("برنامه قطعی‌شده قابل حذف از پیش‌نویس نیست؛ نوبت را از تقویم مدیریت کنید.")
        plan.delete()
    messages.success(request, "برنامه پیشنهادی حذف شد.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def confirm_service_plan(request, pk, plan_id):
    """Book the bridal slot through the shared multi-salon scheduling engine."""
    from django.http import HttpResponseBadRequest
    from apps.appointments.services.scheduling import create_appointment, SchedulingError
    from apps.appointments.models import Appointment
    from apps.salons.models import Salon

    with transaction.atomic():
        # Lock in the same user -> salon order as the booking engine, without
        # holding a case/plan lock while waiting for the specialist identity.
        preliminary = get_object_or_404(BridalServicePlan.scoped(request.salon).select_related("staff"), pk=plan_id, case_id=pk)
        from apps.staff.identity import specialist_user_id
        from django.contrib.auth import get_user_model
        user_id = specialist_user_id(preliminary.staff)
        if user_id is not None:
            get_user_model().objects.select_for_update().get(pk=user_id)
        Salon.objects.select_for_update().get(pk=request.salon.pk)
        plan = get_object_or_404(BridalServicePlan.scoped(request.salon).select_for_update().select_related("case__customer", "staff", "service"), pk=plan_id, case_id=pk)
        if plan.appointment_id:
            messages.info(request, "این خدمت قبلاً در تقویم ثبت شده است.")
            return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))
        if plan.case.status == BridalCase.Status.CANCELLED or plan.start_at < timezone.now() or timezone.localtime(plan.start_at).date() != plan.case.event_date:
            return HttpResponseBadRequest("پرونده یا زمان برنامه دیگر قابل رزرو نیست.")
        if not _finishes_by_ready_time(plan.end_at, plan.case.ready_time):
            return HttpResponseBadRequest("زمان پایان خدمت از ساعت آماده‌بودن عروس عبور می‌کند.")
        if (plan.end_at - plan.start_at).total_seconds() != plan.service.duration_minutes * 60:
            return HttpResponseBadRequest("مدت خدمت تغییر کرده است؛ برنامه را اصلاح کنید.")
        if BridalServicePlan.scoped(request.salon).filter(staff=plan.staff, appointment__isnull=True, start_at__lt=plan.end_at, end_at__gt=plan.start_at).exclude(pk=plan.pk).exists():
            return HttpResponseBadRequest("برنامه پیشنهادی دیگری برای این متخصص تداخل دارد.")
        if str(plan.service_id) not in {str(item.get("id")) for item in plan.case.package_snapshot.get("services", [])}:
            return HttpResponseBadRequest("این خدمت دیگر در پکیج توافق‌شده موجود نیست.")
        try:
            appointment = create_appointment(
                salon=request.salon, customer=plan.case.customer, staff=plan.staff,
                service=plan.service, start=plan.start_at, actor=request.user,
                source=Appointment.Source.INTERNAL,
                notes=f"رزرو خدمات عروس — پرونده {plan.case_id}",
            )
        except SchedulingError as exc:
            return HttpResponseBadRequest("رزرو ممکن نیست: " + str(exc))
        plan.appointment = appointment
        plan.save(update_fields=["appointment", "updated_at"])
    messages.success(request, "خدمت عروس به‌صورت قطعی در تقویم سالن رزرو شد.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def update_service_plan(request, pk, plan_id):
    """Reschedule a draft without altering confirmed calendar appointments."""
    from django.http import HttpResponseBadRequest
    from django.utils.dateparse import parse_datetime
    from apps.appointments.services.scheduling import staff_is_available, has_overlap, SchedulingError
    from apps.salons.models import Salon
    from apps.staff.models import StaffProfile

    raw_staff = request.POST.get("staff_id", "")
    if not raw_staff.isascii() or not raw_staff.isdigit() or len(raw_staff) > 18:
        return HttpResponseBadRequest("متخصص نامعتبر است.")
    start = parse_datetime(request.POST.get("start_at", ""))
    end = parse_datetime(request.POST.get("end_at", ""))
    if start is None or end is None:
        return HttpResponseBadRequest("زمان برنامه نامعتبر است.")
    if timezone.is_naive(start):
        start = timezone.make_aware(start, timezone.get_current_timezone())
    if timezone.is_naive(end):
        end = timezone.make_aware(end, timezone.get_current_timezone())
    with transaction.atomic():
        Salon.objects.select_for_update().get(pk=request.salon.pk)
        plan = get_object_or_404(BridalServicePlan.scoped(request.salon).select_for_update().select_related("case", "service"), pk=plan_id, case_id=pk)
        if plan.appointment_id:
            return HttpResponseBadRequest("نوبت قطعی را فقط از تقویم سالن تغییر دهید.")
        staff = StaffProfile.scoped(request.salon).filter(pk=int(raw_staff)).first()
        if not staff or plan.case.status == BridalCase.Status.CANCELLED or start >= end or start < timezone.now():
            return HttpResponseBadRequest("اطلاعات برنامه قابل قبول نیست.")
        if timezone.localtime(start).date() != plan.case.event_date or timezone.localtime(end).date() != plan.case.event_date:
            return HttpResponseBadRequest("زمان باید در روز مراسم باشد.")
        if not _finishes_by_ready_time(end, plan.case.ready_time):
            return HttpResponseBadRequest("پایان خدمت نباید بعد از ساعت آماده‌بودن عروس باشد.")
        if (end - start).total_seconds() != plan.service.duration_minutes * 60 or not staff.services.filter(pk=plan.service_id).exists():
            return HttpResponseBadRequest("متخصص یا مدت خدمت نامعتبر است.")
        try:
            staff_is_available(staff, start, end)
        except SchedulingError as exc:
            return HttpResponseBadRequest(str(exc))
        if has_overlap(request.salon, staff.pk, start, end) or BridalServicePlan.scoped(request.salon).filter(
            staff=staff, appointment__isnull=True, start_at__lt=end, end_at__gt=start,
        ).exclude(pk=plan.pk).exists():
            return HttpResponseBadRequest("این بازه با برنامه دیگری تداخل دارد.")
        plan.staff = staff
        plan.start_at = start
        plan.end_at = end
        plan.save(update_fields=["staff", "start_at", "end_at", "updated_at"])
    messages.success(request, "زمان‌بندی پیشنهادی به‌روزرسانی شد.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def cancel_confirmed_service(request, pk, plan_id):
    """Cancel a confirmed bridal appointment using the normal finance-safe lifecycle."""
    from django.http import HttpResponseBadRequest
    if request.POST.get("confirm_cancel") != "yes":
        return HttpResponseBadRequest("برای لغو نوبت، تأیید صریح لازم است.")
    from django.http import HttpResponseBadRequest
    from apps.appointments.services.lifecycle import cancel_appointment, AppointmentLifecycleError
    from apps.appointments.models import Appointment

    with transaction.atomic():
        plan = get_object_or_404(
            BridalServicePlan.scoped(request.salon).select_for_update().select_related("appointment"),
            pk=plan_id, case_id=pk,
        )
        if not plan.appointment_id:
            return HttpResponseBadRequest("برای این برنامه نوبت قطعی وجود ندارد.")
        if plan.appointment.status == Appointment.Status.COMPLETED:
            return HttpResponseBadRequest("نوبت انجام‌شده باید از مسیر رسمی مدیریت نوبت‌ها بررسی شود.")
        if plan.appointment.status == Appointment.Status.CANCELLED:
            messages.info(request, "این نوبت قبلاً لغو شده است.")
        else:
            try:
                cancel_appointment(salon=request.salon, appointment_id=plan.appointment_id)
            except AppointmentLifecycleError as exc:
                return HttpResponseBadRequest(str(exc))
            messages.success(request, "نوبت عروس با رعایت کنترل‌های مالی لغو شد.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))


@salon_required
@require_role(SalonMembership.Role.MANAGER)
@require_http_methods(["POST"])
def reopen_cancelled_service_plan(request, pk, plan_id):
    """Return a cancelled booking to draft state without deleting its history."""
    from django.http import HttpResponseBadRequest
    from apps.appointments.models import Appointment
    from apps.salons.models import Salon
    with transaction.atomic():
        Salon.objects.select_for_update().get(pk=request.salon.pk)
        plan = get_object_or_404(
            BridalServicePlan.scoped(request.salon).select_for_update().select_related("appointment", "case"),
            pk=plan_id, case_id=pk,
        )
        if plan.case.status == BridalCase.Status.CANCELLED:
            return HttpResponseBadRequest("پرونده لغوشده قابل برنامه‌ریزی مجدد نیست.")
        if not plan.appointment_id or plan.appointment.status != Appointment.Status.CANCELLED:
            return HttpResponseBadRequest("فقط نوبت لغوشده را می‌توان به پیش‌نویس بازگرداند.")
        # The original appointment remains in the calendar's cancellation history.
        # Detach it so the draft can be rescheduled and booked again.
        plan.appointment = None
        plan.save(update_fields=["appointment", "updated_at"])
    messages.success(request, "برنامه به حالت پیشنهادی بازگشت. پیش از تأیید دوباره، زمان و متخصص را بررسی کنید.")
    return redirect(reverse("dashboard:bridal") + "?tab=cases&edit=case&id=" + str(pk))
