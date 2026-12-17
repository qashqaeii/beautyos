"""Owner-only guest financial workspace, backed by existing financial services."""
from uuid import uuid4
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Sum, Q
from django.shortcuts import redirect, render
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.core.fields import TomanAmountField
from apps.finance.ledger import MAX_MONEY
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.staff.models import GuestVisit, GuestVisitObligation, GuestVisitPayment, StaffProfile
from apps.staff.guest_finance import recognize_visit, pay_visit
from apps.commissions.models import CommissionEntry, CommissionSettlement
from apps.commissions.services import create_settlement


class GuestFinancialAction(forms.Form):
    target = forms.IntegerField(min_value=1, max_value=MAX_MONEY, widget=forms.HiddenInput)
    request_key = forms.UUIDField(widget=forms.HiddenInput, required=False)
    amount = TomanAmountField(label="مبلغ (تومان)", min_value=1, max_value=MAX_MONEY, required=False)
    note = forms.CharField(label="توضیحات", max_length=255, required=False, widget=forms.TextInput(attrs={"class":"input-field"}))


@salon_required
@require_http_methods(["GET", "POST"])
def guest_finances(request):
    if not request.membership or not request.membership.is_active or request.membership.role != SalonMembership.Role.OWNER:
        raise PermissionDenied
    salon = request.salon
    from apps.salons.entitlements import entitlements_for
    if not entitlements_for(salon).is_solo and not GuestVisit.scoped(salon).exists():
        raise PermissionDenied
    if request.method == "POST" and request.POST.get("action") == "settle_guest":
        payload = request.POST.copy()
        payload["amount"] = request.POST.get("amount_toman", "")
        payload["target"] = request.POST.get("staff_id", "")
        form = GuestFinancialAction(payload)
        if form.is_valid():
            data = form.cleaned_data
            try:
                if not data["amount"] or not data["request_key"]:
                    raise ValidationError("مبلغ و شناسه پرداخت الزامی است.")
                staff = StaffProfile.scoped(salon).filter(
                    pk=data["target"], guest__salon=salon).first()
                if staff is None:
                    raise ValidationError("متخصص مهمان معتبر نیست.")
                settlement = create_settlement(salon, staff, data["amount"], data["note"],
                                               request_key=data["request_key"], actor=request.user)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                if request.headers.get("Accept") == "application/json":
                    return JsonResponse({"ok": True, "settlement_id": settlement.pk})
                messages.success(request, "تسویه پورسانت ثبت شد.")
                return redirect(reverse("staff:guest_finances") + "?tab=commission")
        errors = "؛ ".join(str(error) for errors in form.errors.values() for error in errors)
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"ok": False, "error": errors}, status=400)
        messages.error(request, errors)
        return redirect(reverse("staff:guest_finances") + "?tab=commission")
    if request.method == "POST":
        form = GuestFinancialAction(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                action = request.POST.get("action")
                if action == "recognize":
                    recognize_visit(salon=salon, visit_id=data["target"], actor=request.user)
                elif action == "payment":
                    if not data["amount"] or not data["request_key"]:
                        raise ValidationError("مبلغ و شناسه پرداخت الزامی است.")
                    pay_visit(salon=salon, obligation_id=data["target"], amount=data["amount"],
                        request_key=data["request_key"], note=data["note"], actor=request.user)
                else:
                    raise ValidationError("عملیات نامعتبر است.")
                messages.success(request, "عملیات مالی ثبت شد.")
                return redirect(reverse("staff:guest_finances") + ("?tab=fixed" if action == "payment" else "?tab=pending"))
            except ValidationError as exc:
                form.add_error(None, exc)
        for error in form.errors.values():
            messages.error(request, "؛ ".join(error))
    obligations = GuestVisitObligation.scoped(salon).filter(visit__salon=salon, visit__guest__salon=salon).select_related("visit__guest").annotate(
        paid=Sum("payments__amount_toman", filter=Q(payments__salon=salon))).order_by("-visit__day","-pk")
    totals = {"fixed_due":0,"rent_due":0,"fixed_paid":0,"rent_paid":0,"commission_due":0}
    for row in obligations.iterator(chunk_size=200):
        paid = int(row.paid or 0)
        totals[row.kind+"_due"] += max(0,row.amount_toman-paid)
        totals[row.kind+"_paid"] += paid
    page = Paginator(obligations, 12).get_page(request.GET.get("page"))
    for row in page.object_list:
        row.balance = max(0,row.amount_toman-int(row.paid or 0))
        row.request_key = uuid4()
    pending = GuestVisit.scoped(salon).filter(guest__salon=salon, cancelled=False, mode__in=["fixed","rent"],
        amount__gt=0, obligation__isnull=True, day__lte=timezone.localdate()).select_related("guest").order_by("-day","-pk")
    pending = pending.filter(Q(day__lt=timezone.localdate()) | Q(end_time__lte=timezone.localtime().time()))
    pending_page = Paginator(pending,12).get_page(request.GET.get("pending"))
    entries = CommissionEntry.scoped(salon).filter(staff__salon=salon,staff__guest__salon=salon,status=CommissionEntry.Status.RECOGNIZED)
    commissions = list(entries.values("staff_id","staff__display_name","staff__guest__name").annotate(
        recognized=Sum("commission_amount_toman"), settled=Sum("settled_amount_toman")).order_by("staff__display_name"))
    for row in commissions:
        row["balance"] = int(row["recognized"] or 0)-int(row["settled"] or 0)
        totals["commission_due"] += max(0,row["balance"])
        row["name"] = row["staff__display_name"] or row["staff__guest__name"]
        row["request_key"] = uuid4()
    commission_payments = CommissionSettlement.scoped(salon).filter(
        staff__salon=salon, staff__guest__salon=salon).select_related("staff__guest").order_by("-settled_at", "-pk")
    commission_history = Paginator(commission_payments, 12).get_page(request.GET.get("commission_history"))
    totals["commission_paid"] = commission_payments.aggregate(total=Sum("amount_toman"))["total"] or 0
    payments = GuestVisitPayment.scoped(salon).filter(obligation__salon=salon, obligation__visit__salon=salon, obligation__visit__guest__salon=salon).select_related("obligation__visit__guest").order_by("-created_at","-pk")
    history = Paginator(payments,12).get_page(request.GET.get("history"))
    return render(request,"staff/guest_finances.html",{
        "totals":totals,"payable_due":totals["fixed_due"]+totals["commission_due"],"obligations":page,"pending_visits":pending_page,
        "commission_rows":commissions,"history":history,"commission_history":commission_history,
        "debt_today":timezone.localdate(),
    })

