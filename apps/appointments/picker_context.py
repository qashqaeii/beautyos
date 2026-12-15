from __future__ import annotations

from apps.core.utils.phone import display_iran_mobile
from apps.customers.models import Customer
from apps.salons.permissions_policy import P_CUSTOMER_CREATE, P_CUSTOMER_VIEW, P_APPOINTMENT_CREATE, has_permission


def _post_has_new_customer_fields(data) -> bool:
    if data is None:
        return False
    return any(
        (
            (data.get("new_customer_full_name") or "").strip(),
            (data.get("new_customer_first_name") or "").strip(),
            (data.get("new_customer_last_name") or "").strip(),
            (data.get("new_customer_phone") or "").strip(),
        )
    )


def _post_new_customer_mode(data) -> bool:
    if data is None:
        return False
    raw = data.get("new_customer_mode")
    if raw in (True, "on", "true", "1", "True"):
        return True
    if raw in (None, "", "false", "0", "off", "False"):
        return False
    return bool(raw)


def resolve_customer_picker_context(*, form, membership, salon) -> dict:
    from apps.appointments.forms import can_create_booking_customer
    can_create = can_create_booking_customer(membership)
    can_search = has_permission(membership, P_CUSTOMER_VIEW) or has_permission(membership, P_APPOINTMENT_CREATE)

    customer_pk = None
    if form.is_bound:
        raw_id = (form.data.get("customer") or "").strip()
        if raw_id:
            customer_pk = raw_id
    else:
        cust = form.initial.get("customer")
        if cust:
            customer_pk = str(cust.pk if isinstance(cust, Customer) else cust)

    selected_display = None
    if customer_pk:
        try:
            pk = int(customer_pk)
        except (TypeError, ValueError):
            pk = 0
        inst = Customer.scoped(salon).filter(pk=pk, is_deleted=False).first() if 0 < pk <= 2**63 - 1 else None
        if inst and not has_permission(membership, P_CUSTOMER_VIEW):
            from apps.appointments.forms import specialist_booking_customers
            staff = getattr(form, "locked_staff", None)
            query = form.data.get("customer_search", "") if form.is_bound else ""
            if not staff or not specialist_booking_customers(salon, staff, query).filter(pk=inst.pk).exists():
                inst = None
        if inst:
            selected_display = {
                "full_name": inst.full_name,
                "phone_display": display_iran_mobile(inst.phone),
            }
        else:
            customer_pk = None

    if not can_create and not can_search:
        mode = "none"
    elif customer_pk and selected_display:
        mode = "selected"
    elif not can_create:
        mode = "search"
    elif form.is_bound:
        raw_customer = (form.data.get("customer") or "").strip()
        if raw_customer and selected_display:
            mode = "selected"
        elif _post_new_customer_mode(form.data) or _post_has_new_customer_fields(form.data):
            mode = "new"
        elif (form.data.get("customer_search") or "").strip() and not raw_customer:
            mode = "search"
        else:
            mode = "search"
    else:
        mode = "search"

    return {
        "picker_initial_mode": mode,
        "selected_customer_display": selected_display,
        "perms_customer_create": can_create,
        "perms_customer_search": can_search,
        "customer_picker_config": {
            "searchUrl": "",
            "customerId": customer_pk or "",
            "initialQuery": (
                (form.data.get("customer_search") if form.is_bound else form.initial.get("customer_search", "")) or ""
            ),
            "initialMode": mode,
            "selectedName": (selected_display or {}).get("full_name", ""),
            "selectedPhone": (selected_display or {}).get("phone_display", ""),
            "fullName": (form["new_customer_full_name"].value() if "new_customer_full_name" in form.fields else "") or "",
            "firstName": (form["new_customer_first_name"].value() if "new_customer_first_name" in form.fields else "")
            or "",
            "lastName": (form["new_customer_last_name"].value() if "new_customer_last_name" in form.fields else "")
            or "",
            "newPhone": (form["new_customer_phone"].value() if "new_customer_phone" in form.fields else "") or "",
            "canCreateCustomer": can_create,
            "searchOnly": not can_create and can_search,
        },
    }
