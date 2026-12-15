from uuid import uuid4

from django import forms
from django.core.paginator import Paginator
from django.db.models import Q, Sum, Count, F, Value
from django.db.models.functions import Replace
from django.utils import timezone
from apps.core.fields import TomanAmountField
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.http import Http404
from django.views.decorators.http import require_http_methods

from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.finance.ledger import MAX_MONEY
from apps.finance.ledger_views import StyledForm, RefundForm
from apps.finance.models import MaterialCost, Payment, ProductSale, ProductReturn
from apps.finance.stock_finance import consume_material, return_product, sell_product, set_unit_cost
from apps.inventory.models import InventoryItem
from apps.salons.decorators import salon_required
from apps.salons.entitlements import entitlements_for
from apps.salons.permissions_policy import P_PAYMENT_CREATE, P_FINANCE_REPORTS, P_INVENTORY_MANAGE, P_EXPENSE_MANAGE, has_permission, require_permission


class ItemForm(StyledForm):
    item=forms.ModelChoiceField(queryset=InventoryItem.objects.none(),label="کالا")
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["item"].queryset=InventoryItem.scoped(salon).order_by("name","pk")
        self.fields["item"].label_from_instance=lambda item:f"{item.name} · {item.unit} · موجودی {item.quantity}"

class CostForm(ItemForm):
    unit_cost=TomanAmountField(min_value=1,max_value=MAX_MONEY,label="بهای خرید هر واحد (تومان)")

class SaleForm(ItemForm):
    customer=forms.ModelChoiceField(queryset=Customer.objects.none(),label="مشتری")
    quantity=forms.DecimalField(min_value=0.01,max_digits=12,decimal_places=2,label="تعداد / مقدار")
    unit_price=TomanAmountField(min_value=1,max_value=MAX_MONEY,label="قیمت فروش هر واحد (تومان)")
    method=forms.ChoiceField(choices=Payment.Method.choices,label="روش دریافت")
    request_key=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,salon=salon,**kwargs)
        self.fields["customer"].queryset=Customer.scoped(salon).filter(is_deleted=False).order_by("full_name","pk")
        self.fields["customer"].label_from_instance=lambda row:f"{row.full_name} · {row.phone}"
        self.fields["customer"].empty_label="انتخاب مشتری"
        self.fields["item"].empty_label="انتخاب محصول"

class ConsumeForm(ItemForm):
    appointment=forms.ModelChoiceField(queryset=Appointment.objects.none(),label="نوبت")
    quantity=forms.DecimalField(min_value=0.01,max_digits=12,decimal_places=2,label="مقدار مصرف")
    request_key=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,salon=salon,**kwargs)
        self.fields["appointment"].queryset=Appointment.scoped(salon).filter(status__in=(Appointment.Status.CHECKED_IN,Appointment.Status.COMPLETED)).select_related("customer","service").order_by("-start_at","-pk")
        self.fields["appointment"].label_from_instance=lambda row:f"{row.customer.full_name} · {row.service.name}"


@salon_required
@require_permission(P_PAYMENT_CREATE)
@require_http_methods(["GET","POST"])
def product_sales(request):
    form=SaleForm(request.POST if request.method=="POST" else None,salon=request.salon,initial={"request_key":uuid4()})
    can_report=has_permission(request.membership,P_FINANCE_REPORTS)
    if request.method=="POST" and form.is_valid():
        d=form.cleaned_data
        try:
            sale=sell_product(salon=request.salon,customer_id=d["customer"].pk,item_id=d["item"].pk,quantity=d["quantity"],
                unit_price=d["unit_price"],method=d["method"],request_key=d["request_key"],actor=request.user)
        except ValidationError as exc:form.add_error(None,exc)
        else:return redirect("finance:receipt",payment_id=sale.payment_id)
    from apps.finance.services import parse_finance_range
    span = parse_finance_range(request)
    q = request.GET.get("q", "").strip()[:100]
    range_key = request.GET.get("range", "all")
    if range_key not in ("all", "today", "day", "month"):
        range_key = "all"
    page = None
    totals = {}
    if can_report:
        sales = ProductSale.scoped(request.salon).select_related("payment__customer", "return_record", "item").order_by("-created_at", "-pk")
        if range_key != "all":
            sales = sales.filter(created_at__gte=span["start_dt"], created_at__lt=span["end_dt"])
        if q:
            replacements = (("ي","ی"),("ى","ی"),("ك","ک"),("‌",""),("ـ",""),(" ","")) + tuple(zip("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
            def normalized(field):
                expr = F(field)
                for old,new in replacements:
                    expr = Replace(expr,Value(old),Value(new))
                return expr
            sales = sales.alias(search_item=normalized("item_name"), search_customer=normalized("payment__customer__full_name"), search_phone=normalized("payment__customer__phone"))
            for word in q.replace("‌"," ").split():
                for old,new in replacements:
                    word=word.replace(old,new)
                if word:
                    sales=sales.filter(Q(search_item__icontains=word)|Q(search_customer__icontains=word)|Q(search_phone__icontains=word))
        # Cohort summary: exclude returned sales regardless of return date.
        active = sales.filter(return_record__isnull=True)
        agg = active.aggregate(revenue=Sum("revenue_toman"), cost=Sum("cost_toman"), count=Count("pk"), products=Count("item_id", distinct=True))
        totals = {"revenue": agg["revenue"] or 0, "count": agg["count"], "products": agg["products"], "profit": (agg["revenue"] or 0) - (agg["cost"] or 0)}
        page = Paginator(sales, 6).get_page(request.GET.get("page"))
    items = {str(item.pk): {"quantity": str(item.quantity), "unit": item.unit, "sale_price": str(item.sale_price_toman)} for item in form.fields["item"].queryset}
    return render(request, "finance/product_sales.html", {
        **span, "form": form, "can_report": can_report, "page": page,
        "totals": totals, "q": q, "sales_range": range_key, "item_stock": items,
        "sale_open": request.method == "POST",
        "can_manage_expenses": has_permission(request.membership, P_EXPENSE_MANAGE),
        "can_manage_inventory": has_permission(request.membership, P_INVENTORY_MANAGE),
    })


@salon_required
@require_permission(P_FINANCE_REPORTS)
@require_http_methods(["GET","POST"])
def product_return(request,sale_id):
    sale=get_object_or_404(ProductSale.scoped(request.salon).select_related("payment","item"),pk=sale_id)
    class ReturnForm(StyledForm):
        request_key=forms.UUIDField(widget=forms.HiddenInput)
        reason=forms.CharField(max_length=255,label="علت برگشت کالا")
    form=ReturnForm(request.POST if request.method=="POST" else None,initial={"request_key":uuid4()})
    if request.method=="POST" and form.is_valid():
        try:return_product(salon=request.salon,sale_id=sale.pk,reason=form.cleaned_data["reason"],request_key=form.cleaned_data["request_key"],actor=request.user)
        except ValidationError as exc:form.add_error(None,exc)
        else:return redirect("finance:receipt",payment_id=sale.payment_id)
    return render(request,"finance/product_return.html",{"sale":sale,"form":form})


@salon_required
@require_permission(P_INVENTORY_MANAGE)
@require_http_methods(["GET","POST"])
def materials(request):
    salon=request.salon
    action=request.POST.get("action")
    raw_id = request.GET.get("appointment", "")
    try:
        appointment_id = int(raw_id)
        if appointment_id <= 0 or appointment_id > 2**63 - 1:
            raise ValueError
    except (ValueError, TypeError):
        appointment_id = None
    selected_appointment = (
        Appointment.scoped(salon).filter(
            pk=appointment_id, status__in=(
                Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED,
            ),
        ).select_related("customer", "service").first()
        if appointment_id else None
    )
    # A targeted URL must not silently fall back to the unrestricted form.
    if "appointment" in request.GET and selected_appointment is None:
        raise Http404("نوبت معتبر نیست.")
    quick = bool(selected_appointment and entitlements_for(salon).is_solo)
    from_dashboard = quick and request.GET.get("origin") == "solo"
    if quick and request.method == "POST" and action != "consume":
        return redirect("finance:materials")
    if quick and request.method == "POST" and request.POST.get("appointment") not in (None, str(selected_appointment.pk)):
        raise Http404("نوبت معتبر نیست.")
    cost=CostForm(request.POST if action=="cost" else None,salon=salon,auto_id="cost_%s")
    consume=ConsumeForm(request.POST if action=="consume" else None,salon=salon,
        initial={"request_key":uuid4(), "appointment": selected_appointment.pk if selected_appointment else None},
        auto_id="consume_%s")
    if quick:
        consume.fields["appointment"].queryset = Appointment.scoped(salon).filter(pk=selected_appointment.pk)
        consume.fields["appointment"].disabled = True
        consume.fields["appointment"].widget = forms.HiddenInput()
        if request.method == "GET":
            from apps.inventory.models import StockMovement
            used_ids = StockMovement.scoped(salon).filter(
                appointment=selected_appointment, kind=StockMovement.Kind.OUT,
            ).values("item_id")
            consume.fields["item"].queryset = consume.fields["item"].queryset.exclude(pk__in=used_ids)

    suggestions = []
    if quick:
        from apps.inventory.solo_service_materials import service_material_suggestions
        suggestions = service_material_suggestions(salon, selected_appointment)
        if request.method == "GET":
            preset = request.GET.get("suggested_item", "")
            for row in suggestions:
                if row["available"] and preset == str(row["item"].pk):
                    consume.initial["item"] = row["item"].pk
                    consume.initial["quantity"] = row["quantity"]
                    break

    if request.method=="POST":
        form={"cost":cost,"consume":consume}.get(action)
        if form and form.is_valid():
            d=form.cleaned_data
            try:
                if action=="cost":set_unit_cost(salon=salon,item_id=d["item"].pk,unit_cost=d["unit_cost"],actor=request.user)
                else:consume_material(salon=salon,appointment_id=d["appointment"].pk,item_id=d["item"].pk,quantity=d["quantity"],request_key=d["request_key"],actor=request.user)
            except ValidationError as exc:form.add_error(None,exc)
            else:
                if action == "consume" and selected_appointment and selected_appointment.pk == d["appointment"].pk:
                    if from_dashboard:
                        from django.urls import reverse
                        return redirect(reverse("dashboard:home") + "?day=" + timezone.localtime(selected_appointment.start_at).date().isoformat())
                    return redirect("appointments:detail", pk=selected_appointment.pk)
                return redirect("finance:materials")
    return render(request,"finance/materials.html",{"cost_form":cost,"consume_form":consume,
        "selected_appointment": selected_appointment, "quick_material": quick, "from_dashboard": from_dashboard,
        "material_suggestions": suggestions,
        "items":InventoryItem.scoped(salon).order_by("name")[:50],
        "costs":MaterialCost.scoped(salon).select_related("appointment__service","movement").order_by("-pk")[:40]})
