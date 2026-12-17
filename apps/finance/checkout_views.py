from uuid import uuid4

from django import forms
from django.urls import reverse
from django.core import signing
from django.http import Http404, HttpResponse
from django.utils.html import format_html, format_html_join
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from django.views.decorators.cache import never_cache

from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.finance.checkout import MAX_MONEY, appointment_amounts, issue_invoice
from apps.finance.models import Invoice, Payment, InvoiceLine
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_PAYMENT_CREATE, P_PAYMENT_VIEW, P_FINANCE_REPORTS, P_EXPENSE_MANAGE, has_permission


class CheckoutForm(forms.Form):
    request_key = forms.UUIDField(widget=forms.HiddenInput)
    voucher = forms.IntegerField(required=False,min_value=1,max_value=MAX_MONEY,label="اعتبار اختصاصی")
    discount = forms.IntegerField(label="تخفیف (تومان)", min_value=0, max_value=MAX_MONEY, required=False)
    cash = forms.IntegerField(label="نقدی (تومان)", min_value=0, max_value=MAX_MONEY, required=False)
    card = forms.IntegerField(label="کارت‌خوان (تومان)", min_value=0, max_value=MAX_MONEY, required=False)
    transfer = forms.IntegerField(label="انتقال بانکی (تومان)", min_value=0, max_value=MAX_MONEY, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.visible_fields():
            field.field.widget.attrs.update({"class": "input-field", "inputmode": "numeric", "placeholder": "۰"})


def _require(request, permission):
    if not has_permission(getattr(request, "membership", None), permission):
        raise PermissionDenied


def _checkout_invoice_context(request):
    """Real, permission-scoped invoice figures shared by both checkout screens."""
    if not has_permission(request.membership, P_PAYMENT_VIEW):
        return {"can_view_invoices": False, "latest_invoices": []}
    invoices = Invoice.scoped(request.salon)
    totals = invoices.filter(created_at__date=timezone.localdate()).aggregate(
        count=Count("pk"),
        customers=Count("customer_id", distinct=True),
        amount=Sum("gross_toman"),
    )
    return {
        "can_view_invoices": True,
        "today_invoice_count": totals["count"] or 0,
        "today_customer_count": totals["customers"] or 0,
        "today_gross_toman": totals["amount"] or 0,
        "latest_invoices": invoices.order_by("-created_at", "-pk")[:3],
    }


@salon_required
@require_http_methods(["GET"])
def checkout_customers(request):
    _require(request, P_PAYMENT_CREATE)
    q = request.GET.get("q", "").strip()[:100]
    customers = Customer.scoped(request.salon).filter(is_deleted=False)
    if q:
        customers = customers.filter(Q(full_name__icontains=q) | Q(phone__icontains=q))
    customers_page = Paginator(customers.order_by("full_name", "pk"), 6).get_page(request.GET.get("page"))
    return render(request, "finance/checkout_customers.html", {
        "customers": customers_page.object_list, "customers_page": customers_page,
        "q": q, **_checkout_invoice_context(request),
    })


@salon_required
@require_http_methods(["GET", "POST"])
def checkout(request, customer_id):
    _require(request, P_PAYMENT_CREATE)
    customer = get_object_or_404(Customer.scoped(request.salon), pk=customer_id, is_deleted=False)
    form = CheckoutForm(request.POST if request.method == "POST" else None, initial={"request_key": uuid4()})
    selected = request.POST.getlist("appointment") if request.method == "POST" else [request.GET.get("appointment", "")]
    if request.method == "POST" and form.is_valid():
        try:
            invoice = issue_invoice(salon=request.salon, customer_id=customer.pk,
                appointment_ids=selected, request_key=form.cleaned_data["request_key"],
                discount=form.cleaned_data["discount"] or 0,
                amounts={method: form.cleaned_data[method] or 0 for method in Payment.Method.values}, actor=request.user,voucher_id=form.cleaned_data["voucher"])
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return redirect("finance:invoice_detail", invoice_id=invoice.pk)
    appointments = Appointment.scoped(request.salon).filter(customer=customer, status=Appointment.Status.COMPLETED,
        invoice_line__isnull=True, package_use__isnull=True).select_related("service","staff").prefetch_related("payments").order_by("-start_at","-pk")
    rows=[]
    for appt in appointments[:100]:
        gross, paid, discount, owed=appointment_amounts(appt)
        rows.append({"appointment":appt,"gross":gross,"paid":paid,"discount":discount,"owed":owed,"selected":str(appt.pk) in selected})
    from apps.loyalty.benefits import available_vouchers
    return render(request, "finance/checkout.html", {
        "customer": customer, "form": form, "rows": rows,
        "vouchers": available_vouchers(request.salon, customer),
        "selected_voucher": str(form["voucher"].value() or ""),
        **_checkout_invoice_context(request),
    })


@salon_required
@require_http_methods(["GET"])
def invoice_list(request):
    _require(request, P_PAYMENT_VIEW)
    from django.db.models import Prefetch
    from apps.finance.services import parse_finance_range

    q = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status", "")
    if status not in ("settled", "outstanding"):
        status = ""
    span = parse_finance_range(request)
    range_key = request.GET.get("range", "all")
    if range_key not in ("all", "today", "day", "month"):
        range_key = "all"
    qs = Invoice.scoped(request.salon).order_by("-created_at", "-pk")
    if range_key != "all":
        qs = qs.filter(created_at__gte=span["start_dt"], created_at__lt=span["end_dt"])
    if q:
        number = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).upper().removeprefix("BF-")
        match = Q(customer_name__icontains=q) | Q(customer__phone__icontains=q)
        if number.isascii() and number.isdecimal() and len(number) <= 19 and int(number) <= 2**63-1:
            match |= Q(pk=int(number))
        qs = qs.filter(match)

    # Use the same live balance calculation as invoice_detail, including
    # later payments, refunds and cancelled appointments. Never use the
    # immutable issue-time balance as the present settlement status.
    lines = InvoiceLine.scoped(request.salon).select_related("appointment").prefetch_related("appointment__payments__refunds")
    qs = qs.prefetch_related(Prefetch("lines", queryset=lines, to_attr="directory_lines"))
    rows = []
    totals = {"count": 0, "gross": 0, "settled": 0, "balance": 0}
    for invoice in qs.iterator(chunk_size=200):
        completed = [line for line in invoice.directory_lines if line.appointment.status == Appointment.Status.COMPLETED]
        balance = sum(appointment_amounts(line.appointment)[3] for line in completed)
        # A cancelled invoice is not evidence of payment or settlement.
        state = "cancelled" if not completed else "outstanding" if balance else "settled"
        if status and state != status:
            continue
        totals["count"] += 1
        totals["gross"] += invoice.gross_toman
        totals["settled"] += int(state == "settled")
        totals["balance"] += balance
        rows.append({"invoice": invoice, "balance": balance, "state": state})
    page = Paginator(rows, 8).get_page(request.GET.get("page", 1))
    return render(request, "finance/invoices.html", {
        **span, "page": page, "totals": totals, "q": q, "status": status,
        "invoice_range": range_key,
        "can_checkout": has_permission(request.membership, P_PAYMENT_CREATE),
        "can_view_finance": has_permission(request.membership, P_FINANCE_REPORTS),
        "can_manage_expenses": has_permission(request.membership, P_EXPENSE_MANAGE),
    })


@salon_required
@require_http_methods(["GET"])
@never_cache
def invoice_detail(request, invoice_id):
    _require(request, P_PAYMENT_VIEW)
    invoice = get_object_or_404(Invoice.scoped(request.salon), pk=invoice_id)
    lines=list(invoice.lines.filter(salon=request.salon).select_related("appointment").prefetch_related("appointment__payments__refunds").order_by("pk"))
    current_balance = sum(appointment_amounts(line.appointment)[3] for line in lines
                          if line.appointment.status == Appointment.Status.COMPLETED)
    context = {
        "invoice": invoice, "lines": lines, "current_balance": current_balance,
        "auto_print": request.GET.get("print") == "1",
    }
    if context["auto_print"] or request.GET.get("receipt_print") == "1":
        response = render(request, "finance/receipt_print.html", context)
        # Only the dedicated authenticated print document may be framed.
        response["X-Frame-Options"] = "SAMEORIGIN"
        return response

    context["share_url"] = request.build_absolute_uri(reverse(
        "finance:public_receipt", kwargs={"token": signing.dumps(
            {"invoice": invoice.pk, "salon": str(request.salon.pk)},
            salt="beautyos.receipt.v1",
        )},
    ))
    if request.GET.get("receipt_modal") == "1":
        return render(request, "finance/receipt_embed.html", context)
    context.update(receipts=invoice.payments.filter(salon=request.salon, paid_amount_toman__gt=0),
                   **_checkout_invoice_context(request))
    return render(request, "finance/invoice.html", context)


@require_http_methods(["GET"])
@never_cache
def public_receipt(request, token):
    try:
        data = signing.loads(token, salt="beautyos.receipt.v1", max_age=7 * 24 * 3600)
        invoice = get_object_or_404(Invoice.objects.select_related("salon"), pk=data["invoice"], salon_id=data["salon"], salon__is_active=True)
    except (signing.BadSignature, KeyError, TypeError, ValueError, ValidationError):
        raise Http404
    lines = list(invoice.lines.filter(salon_id=invoice.salon_id).select_related("appointment").prefetch_related("appointment__payments__refunds").order_by("pk"))
    balance = sum(appointment_amounts(line.appointment)[3] for line in lines
                  if line.appointment.status == Appointment.Status.COMPLETED)
    items = format_html_join("", "<p>{} — {} تومان {}</p>", (
        (line.service_name, line.gross_toman, "لغوشده" if line.appointment.status == Appointment.Status.CANCELLED else "") for line in lines
    ))
    html = format_html(
        '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>فیش خدمات</title></head>'
        '<body style="font:16px/1.8 sans-serif;max-width:420px;margin:24px auto;padding:16px"><h2>{}</h2><p>فیش شماره {}</p>{}<hr>'
        '<p>جمع خدمات: {} تومان</p><p>تخفیف قبلی: {} تومان</p><p>تخفیف صدور: {} تومان</p><p>پرداخت قبلی: {} تومان</p><p>دریافتی هنگام صدور: {} تومان</p><strong>مانده فعلی: {} تومان</strong></body></html>',
        invoice.salon.name, invoice.invoice_number, items, invoice.gross_toman,
        invoice.prior_discount_toman, invoice.discount_toman, invoice.prior_paid_toman,
        invoice.received_toman, balance,
    )
    response = HttpResponse(html)
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response

