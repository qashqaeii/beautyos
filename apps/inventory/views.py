from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import F, Q, Value
from django.db.models.functions import Replace
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.inventory.forms import (
    INVENTORY_CATEGORY_PRESETS,
    InventoryCategoryForm,
    InventoryCategoryQuickForm,
    InventoryItemCreateForm,
    InventoryPriceForm,
    StockQuantityForm,
    inventory_category_queryset,
)
from apps.inventory.models import InventoryCategory, InventoryItem, StockMovement
from apps.inventory.solo_purchase import purchase_suggestion
from apps.inventory.solo_consumption import consumption_review
from apps.inventory.solo_forecast import stock_forecast
from apps.inventory.services import apply_movement, create_inventory_item, update_inventory_prices
from django.views.decorators.http import require_http_methods
from apps.salons.decorators import salon_required
from apps.salons.entitlements import entitlements_for
from apps.salons.permissions_policy import P_INVENTORY_MANAGE, require_permission


def _inventory_list_queryset(salon, *, query: str, category_key: str):
    qs = InventoryItem.scoped(salon).select_related("category").order_by("name")
    if query:
        replacements = (("ي","ی"),("ى","ی"),("ك","ک"),("‌",""),("ـ",""),(" ",""))
        name, cat = F("name"), F("category__name")
        for old,new in replacements:
            name,cat = Replace(name,Value(old),Value(new)),Replace(cat,Value(old),Value(new))
        qs = qs.alias(search_name=name,search_category=cat)
        for word in query.replace("‌"," ").split()[:8]:
            for old,new in replacements:
                word=word.replace(old,new)
            if word:
                qs=qs.filter(Q(search_name__icontains=word)|Q(search_category__icontains=word))
    if category_key == "none":
        qs = qs.filter(category__isnull=True)
    elif category_key.isascii() and category_key.isdigit() and len(category_key)<=18:
        qs = qs.filter(category_id=int(category_key))
    return qs


def _inventory_list_context(
    request,
    *,
    item_form=None,
    create_modal_open: bool = False,
    category_panel_open: bool = False,
    category_error: str = "",
    new_category_name: str = "",
):
    query = (request.GET.get("q") or "").strip()[:120]
    category_key = request.GET.get("category", "")
    categories = inventory_category_queryset(request.salon)
    solo_inventory = entitlements_for(request.salon).is_solo
    stock_filter = request.GET.get("stock", "")
    if stock_filter not in ("", "reorder", "out", "low", "ok"):
        stock_filter = ""
    base = _inventory_list_queryset(request.salon, query=query, category_key=category_key)
    all_items = list(InventoryItem.scoped(request.salon))
    out_count = sum(i.is_out_of_stock for i in all_items)
    low_only_count = sum(i.is_low_stock for i in all_items)
    totals = {"count":len(all_items),"out":out_count,"reorder":out_count+low_only_count,
              "value":sum(i.stock_value_toman for i in all_items),
              "unpriced":sum(i.quantity>0 and not i.purchase_price_toman for i in all_items)}
    sort = request.GET.get("sort","name")
    sorts = {"name":("name","pk"),"quantity":("quantity","name","pk"),"quantity_desc":("-quantity","name","pk"),"purchase":("purchase_price_toman","pk"),"sale":("sale_price_toman","pk")}
    if sort not in sorts: sort="name"
    view = "card" if request.GET.get("view")=="card" else "table"
    if stock_filter == "reorder":
        base = base.filter(Q(quantity__lte=0) | Q(quantity__gt=0, quantity__lte=F("minimum_quantity")))
    elif stock_filter == "out":
        base = base.filter(quantity__lte=0)
    elif stock_filter == "low":
        base = base.filter(quantity__gt=0, quantity__lte=F("minimum_quantity"))
    if stock_filter == "ok":
        base=base.filter(quantity__gt=0).filter(quantity__gt=F("minimum_quantity"))
    items = list(base.order_by(*sorts[sort]))
    low_count = sum(1 for i in items if i.is_low_stock or i.is_out_of_stock)
    purchase_summary = None
    if solo_inventory:
        suggestions = []
        for item in items:
            item.purchase_suggestion = purchase_suggestion(item)
            if item.purchase_suggestion is not None:
                suggestions.append(item.purchase_suggestion)
        purchase_summary = {
            "count": len(suggestions),
            "known_cost_count": sum(row["estimated_cost"] is not None for row in suggestions),
            "estimated_cost": sum(row["estimated_cost"] for row in suggestions if row["estimated_cost"] is not None),
            "missing_cost_count": sum(row["estimated_cost"] is None for row in suggestions),
        }
    consumption = consumption_review(request.salon, items=items) if solo_inventory else None
    if consumption is not None:
        for item in items:
            item.consumption_summary = consumption["rows"].get(item.pk)
    forecast = stock_forecast(request.salon, items=items) if solo_inventory else None
    if forecast is not None:
        for item in items:
            item.stock_forecast = forecast["rows"].get(item.pk)
    pager = Paginator(items, 12).get_page(request.GET.get("page"))
    page_numbers=list(pager.paginator.get_elided_page_range(pager.number,on_each_side=1,on_ends=1))
    if item_form is None:
        item_form = InventoryItemCreateForm(salon=request.salon)
    return {
        "items": pager.object_list, "inventory_page": pager,
        "totals":totals,"view":view,"sort":sort,"page_numbers":page_numbers,
        "solo_inventory": solo_inventory, "stock_filter": stock_filter,
        "purchase_summary": purchase_summary,
        "consumption": consumption,
        "forecast": forecast,
        "out_count": out_count, "low_only_count": low_only_count,
        "reorder_count": out_count + low_only_count,
        "categories": categories,
        "query": query,
        "category_key": category_key,
        "low_count": low_count,
        "stock_value": sum(i.stock_value_toman for i in items),
        "form": item_form,
        "create_modal_open": create_modal_open,
        "category_panel_open": category_panel_open,
        "category_error": category_error,
        "new_category_name": new_category_name,
    }


def _handle_item_create_post(request):
    category_panel_open = False
    category_error = ""
    new_category_name = ""
    intent = request.POST.get("intent", "save_item")

    if intent == "add_category":
        new_category_name = (request.POST.get("new_category_name") or "").strip()
        category_panel_open = True
        cat_form = InventoryCategoryQuickForm({"name": new_category_name}, salon=request.salon)
        item_form = InventoryItemCreateForm(request.POST, salon=request.salon)
        if cat_form.is_valid():
            category = cat_form.save()
            data = request.POST.copy()
            data["category"] = str(category.pk)
            item_form = InventoryItemCreateForm(data, salon=request.salon)
            category_panel_open = False
            new_category_name = ""
            messages.success(request, "دسته‌بندی اضافه شد.")
        elif cat_form.errors.get("name"):
            category_error = cat_form.errors["name"][0]
        return False, item_form, category_panel_open, category_error, new_category_name

    item_form = InventoryItemCreateForm(request.POST, salon=request.salon)
    if item_form.is_valid():
        data = item_form.cleaned_data
        create_inventory_item(
            salon=request.salon,
            name=data["inventory_product_name"],
            unit=data["unit"],
            minimum_quantity=data["minimum_quantity"] or 0,
            category=data.get("category"),
            initial_quantity=data.get("initial_quantity") or 0,
            purchase_price_toman=data.get("purchase_price_toman") or 0,
            sale_price_toman=data.get("sale_price_toman") or 0,
            actor=request.user,
        )
        messages.success(request, "محصول ثبت شد.")
        return True, item_form, category_panel_open, category_error, new_category_name

    return False, item_form, category_panel_open, category_error, new_category_name


@salon_required
@require_permission(P_INVENTORY_MANAGE)
def list_items(request):
    create_modal_open = request.GET.get("create") == "1"
    ctx = _inventory_list_context(request, create_modal_open=create_modal_open)
    return render(request, "inventory/list.html", ctx)


@salon_required
@require_permission(P_INVENTORY_MANAGE)
def item_create(request):
    if request.method == "GET":
        params = request.GET.copy()
        params.pop("create", None)
        params["create"] = "1"
        return redirect(f"{reverse('inventory:list')}?{params.urlencode()}")

    ok, item_form, category_panel_open, category_error, new_category_name = _handle_item_create_post(request)
    if ok:
        return redirect("inventory:list")

    ctx = _inventory_list_context(
        request,
        item_form=item_form,
        create_modal_open=True,
        category_panel_open=category_panel_open,
        category_error=category_error,
        new_category_name=new_category_name,
    )
    return render(request, "inventory/list.html", ctx)


@salon_required
@require_permission(P_INVENTORY_MANAGE)
def categories_manage(request):
    create_form = InventoryCategoryQuickForm(salon=request.salon)
    edit_error = None
    if request.method == "POST":
        if request.POST.get("intent") == "create":
            create_form = InventoryCategoryQuickForm({"name": request.POST.get("name", "")}, salon=request.salon)
            if create_form.is_valid():
                create_form.save()
                messages.success(request, "دسته‌بندی اضافه شد.")
                return redirect("inventory:categories")
        elif request.POST.get("intent") == "edit":
            category = get_object_or_404(InventoryCategory.scoped(request.salon), pk=request.POST.get("category_id"))
            form = InventoryCategoryForm(request.POST, instance=category)
            if form.is_valid():
                form.save()
                messages.success(request, "نام دسته به‌روزرسانی شد.")
                return redirect("inventory:categories")
            edit_error = {"pk": category.pk, "form": form}
    context = _inventory_list_context(request)
    context.update({
        "category_dialog_open": True,
        "category_create_form": create_form,
        "category_edit_error": edit_error,
        "uncategorized_count": InventoryItem.scoped(request.salon).filter(category__isnull=True).count(),
        "category_presets": INVENTORY_CATEGORY_PRESETS,
    })
    return render(request, "inventory/list.html", context)


@salon_required
@require_permission(P_INVENTORY_MANAGE)
def stock_in(request, pk):
    item = get_object_or_404(InventoryItem.scoped(request.salon), pk=pk)
    if request.method == "POST":
        form = StockQuantityForm(request.POST)
    else:
        form = StockQuantityForm()
    if request.method == "POST" and form.is_valid():
        apply_movement(
            salon=request.salon,
            item=item,
            kind=StockMovement.Kind.IN,
            quantity=form.cleaned_data["quantity"],
            note=form.cleaned_data.get("note", ""),
        )
        messages.success(request, "ورود موجودی ثبت شد.")
        return redirect("inventory:list")
    return render(request, "inventory/list.html", {**_inventory_list_context(request), "operation": {
            "item": item,
            "form": form,
            "kind": "in",
            "page_title": "ثبت ورود موجودی",
            "submit_label": "ثبت ورود",
        }})


@salon_required
@require_permission(P_INVENTORY_MANAGE)
def stock_out(request, pk):
    item = get_object_or_404(InventoryItem.scoped(request.salon), pk=pk)
    if request.method == "POST":
        form = StockQuantityForm(request.POST)
    else:
        form = StockQuantityForm()
    if request.method == "POST" and form.is_valid():
        try:
            apply_movement(
                salon=request.salon,
                item=item,
                kind=StockMovement.Kind.OUT,
                quantity=form.cleaned_data["quantity"],
                note=form.cleaned_data.get("note", ""),
            )
            messages.success(request, "مصرف موجودی ثبت شد.")
            return redirect("inventory:list")
        except ValidationError as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            messages.error(request, msg)
    return render(request, "inventory/list.html", {**_inventory_list_context(request), "operation": {
            "item": item,
            "form": form,
            "kind": "out",
            "page_title": "ثبت مصرف موجودی",
            "submit_label": "ثبت مصرف",
        }})


@salon_required
@require_permission(P_INVENTORY_MANAGE)
@require_http_methods(["GET", "POST"])
def item_prices(request, pk):
    item = get_object_or_404(InventoryItem.scoped(request.salon), pk=pk)
    form = InventoryPriceForm(request.POST if request.method == "POST" else None,
        initial={"purchase_price_toman": item.purchase_price_toman, "sale_price_toman": item.sale_price_toman})
    if request.method == "POST" and form.is_valid():
        update_inventory_prices(salon=request.salon, item_id=item.pk, actor=request.user,
            purchase=form.cleaned_data["purchase_price_toman"] or 0,
            sale=form.cleaned_data["sale_price_toman"] or 0)
        messages.success(request, "قیمت محصول به‌روزرسانی شد.")
        return redirect("inventory:list")
    from apps.audit.models import AuditLog
    history = AuditLog.objects.filter(salon=request.salon, entity_type="inventory_price",
        entity_id=str(item.pk)).order_by("-pk")[:20]
    return render(request, "inventory/list.html", {**_inventory_list_context(request), "operation": {"item": item, "form": form, "history": history, "kind": "prices", "page_title": "قیمت‌گذاری محصول", "submit_label": "ذخیره قیمت‌ها"}})


@salon_required
@require_permission(P_INVENTORY_MANAGE)
@require_http_methods(["GET"])
def item_history(request, pk):
    item=get_object_or_404(InventoryItem.scoped(request.salon),pk=pk)
    movements=StockMovement.scoped(request.salon).filter(item=item).order_by("-created_at","-pk")
    return render(request,"inventory/list.html",{**_inventory_list_context(request),
        "movement_item":item,"movement_page":Paginator(movements,20).get_page(request.GET.get("movement_page"))})
