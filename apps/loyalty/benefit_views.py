from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse
from uuid import uuid4
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.audit.models import AuditLog
from apps.core.fields import TomanAmountField
from apps.core.forms import PersianForm
from apps.customers.models import Customer
from apps.loyalty.benefits import register_referral
from apps.loyalty.models import Referral, LoyaltyVoucher
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_LOYALTY_MANAGE, require_permission


class BenefitForm(PersianForm):
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,**kwargs)
        customers=Customer.scoped(salon).filter(is_deleted=False).order_by("full_name","pk")
        for field in self.fields.values():
            if isinstance(field,forms.ModelChoiceField):field.queryset=customers
            field.widget.attrs["class"]="input-field"


class ReferralForm(BenefitForm):
    referrer=forms.ModelChoiceField(queryset=Customer.objects.none(),label="معرف")
    referred=forms.ModelChoiceField(queryset=Customer.objects.none(),label="مشتری جدید")


class VoucherForm(BenefitForm):
    request_key=forms.UUIDField(widget=forms.HiddenInput, required=False)
    customer=forms.ModelChoiceField(queryset=Customer.objects.none(),label="مشتری")
    title=forms.CharField(max_length=100,label="عنوان تخفیف")
    amount_toman=TomanAmountField(min_value=1,max_value=10**12,label="اعتبار تخفیف (تومان)")
    expires_on=forms.DateField(label="مهلت مصرف",initial=timezone.localdate)

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["expires_on"].widget.attrs["portal_target"]="#club-voucher"
        if not self.is_bound:
            self.initial.setdefault("request_key", uuid4())


@salon_required
@require_permission(P_LOYALTY_MANAGE)
@require_http_methods(["GET","POST"])
def referrals(request):
    from apps.customers.solo_crm import is_solo_owner
    from apps.loyalty.solo_referrals import eligible_referrers, referral_rows, referral_summary
    from django.core.paginator import Paginator
    from django.db.models import Q
    from django.http import Http404
    solo = is_solo_owner(request)
    customer = None
    if solo and request.GET.get("customer"):
        raw = request.GET["customer"]
        if not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not 0<int(raw)<2**63:
            raise Http404
        customer = get_object_or_404(Customer.scoped(request.salon),pk=int(raw),is_deleted=False)
    initial = {"referred":customer.pk} if customer else {}
    form=ReferralForm(request.POST if request.method=="POST" else None,salon=request.salon,initial=initial)
    if solo:
        referrers = eligible_referrers(request.salon).order_by("full_name","pk")
        if customer:
            referrers=referrers.exclude(pk=customer.pk)
            form.fields["referred"].queryset=Customer.scoped(request.salon).filter(pk=customer.pk,is_deleted=False)
            form.fields["referred"].disabled=True
        form.fields["referrer"].queryset=referrers
        from apps.loyalty.customer_picker import configure_picker
        search_url=reverse("loyalty:customer_search")
        configure_picker(form,"referrer",search_url+"?kind=referrer"+(f"&exclude={customer.pk}" if customer else ""))
        configure_picker(form,"referred",search_url+"?kind=customer")
    destination=reverse("loyalty:referrals") + (f"?customer={customer.pk}" if customer else "")
    if request.method=="POST" and form.is_valid():
        d=form.cleaned_data
        try:register_referral(salon=request.salon,referrer_id=d["referrer"].pk,referred_id=d["referred"].pk,actor=request.user)
        except ValidationError as exc:form.add_error(None,exc)
        else:
            messages.success(request,"معرف مشتری ثبت شد.")
            return redirect(destination)
    rows=referral_rows(request.salon).select_related("referrer","referred").order_by("-pk")
    if customer:
        rows=rows.filter(Q(referrer=customer)|Q(referred=customer))
    status=request.GET.get("status","")
    if status in ("pending","awarded","reversed"):
        rows=rows.filter(status=status)
    else:
        status=""
    page=Paginator(rows,12).get_page(request.GET.get("page"))
    return render(request,"loyalty/referrals.html",{"form":form,"rows":page,"referral_page":page,"referral_customer":customer,"referral_status":status,"referral_summary":referral_summary(request.salon) if solo else None,"customer_summary":referral_summary(request.salon,customer) if customer else None})


@salon_required
@require_permission(P_LOYALTY_MANAGE)
@require_http_methods(["GET","POST"])
def vouchers(request):
    action=request.POST.get("action")
    from apps.customers.solo_crm import is_solo_owner
    customer = None
    if is_solo_owner(request) and request.GET.get("customer"):
        raw = request.GET["customer"]
        if not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not 0<int(raw)<2**63:
            from django.http import Http404
            raise Http404
        customer = get_object_or_404(Customer.scoped(request.salon), pk=int(raw), is_deleted=False)
    initial = {"customer": customer.pk} if customer else {}
    form=VoucherForm(request.POST if action=="create" else None,salon=request.salon,initial=initial)
    if customer:
        form.fields["customer"].queryset = Customer.scoped(request.salon).filter(pk=customer.pk,is_deleted=False)
        form.fields["customer"].disabled = True
    if is_solo_owner(request):
        from apps.loyalty.customer_picker import configure_picker
        configure_picker(form,"customer",reverse("loyalty:customer_search")+"?kind=customer")
    destination = reverse("loyalty:vouchers") + (f"?customer={customer.pk}" if customer else "")
    if request.method=="POST" and action=="create" and form.is_valid():
        d=form.cleaned_data.copy()
        key=d.pop("request_key",None)
        if d["expires_on"]<timezone.localdate():
            form.add_error("expires_on","مهلت مصرف نباید در گذشته باشد.")
        else:
            with transaction.atomic():
                from apps.salons.models import Salon
                Salon.objects.select_for_update(no_key=True).get(pk=request.salon.pk)
                if key and AuditLog.objects.filter(salon=request.salon,entity_type="loyalty_voucher",action=AuditLog.Action.CREATE,metadata__request_key=str(key)).exists():
                    messages.info(request,"این اعتبار قبلاً صادر شده است.")
                    return redirect(destination)
                locked = Customer.scoped(request.salon).select_for_update(no_key=True).filter(pk=d["customer"].pk,is_deleted=False).first()
                if locked is None:
                    form.add_error("customer","مشتری دیگر فعال نیست.")
                else:
                    d["customer"]=locked
                    row=LoyaltyVoucher.objects.create(salon=request.salon,**d)
                    AuditLog.objects.create(salon=request.salon,actor=request.user,action=AuditLog.Action.CREATE,entity_type="loyalty_voucher",entity_id=str(row.pk),message="اعتبار اختصاصی مشتری",metadata={"amount_toman":row.amount_toman,"request_key":str(key) if key else None})
                    messages.success(request,"اعتبار اختصاصی صادر شد.")
                    return redirect(destination)
    if request.method=="POST" and action=="pause":
        try:
            pk=int(request.POST.get("pk",""))
            if not 0<pk<=2**63-1:raise ValueError
            with transaction.atomic():
                rows=LoyaltyVoucher.scoped(request.salon).filter(pk=pk,invoice__isnull=True,customer__salon=request.salon)
                if customer:
                    rows=rows.filter(customer=customer)
                row=rows.select_for_update(of=("self",)).first()
                if row and row.is_active:
                    row.is_active=False
                    row.save(update_fields=["is_active","updated_at"])
                    AuditLog.objects.create(salon=request.salon,actor=request.user,action=AuditLog.Action.UPDATE,entity_type="loyalty_voucher",entity_id=str(row.pk),message="غیرفعال کردن اعتبار")
        except (ValueError,TypeError): messages.error(request,"اعتبار معتبر نیست.")
        return redirect(destination)
    rows=LoyaltyVoucher.scoped(request.salon).filter(customer__salon=request.salon)
    if customer:
        rows=rows.filter(customer=customer)
    from django.core.paginator import Paginator
    page=Paginator(rows.select_related("customer","invoice").order_by("-pk"),12).get_page(request.GET.get("page"))
    return render(request,"loyalty/vouchers.html",{"form":form,"rows":page,"voucher_page":page,"voucher_customer":customer,"today":timezone.localdate()})
