"""Bounded, tenant-scoped customer search for internal booking."""
from django.db.models import Q, Case, When, Value, IntegerField, Max, Count, F
from apps.core.utils.phone import display_iran_mobile, normalize_iran_mobile
from apps.customers.models import Customer


def picker_match(query):
    q = (query or "").strip()[:160]
    digits = q.rsplit("·", 1)[-1].strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    exact = Q(pk__in=[])
    try:
        exact = Q(phone=normalize_iran_mobile(digits)) if digits and all(ch in "0123456789+ -()" for ch in digits) else exact
    except ValueError:
        pass
    if not q:
        return Q(), exact
    compact = "".join(ch for ch in digits if ch.isdigit())
    if len(compact) >= 3 and all(ch in "0123456789+ -()" for ch in digits):
        partial = compact[1:] if compact.startswith("09") else compact
        return Q(phone__contains=partial) | exact, exact
    words = q.split()
    match = Q()
    for word in words[:8]:
        match &= Q(full_name__icontains=word)
    return match | exact, exact


def picker_page(salon, query, *, staff=None, offset=0, limit=10):
    from apps.appointments.models import Appointment
    q = (query or "").strip()[:160]
    match, exact = picker_match(q)
    qs = Customer.scoped(salon).filter(is_deleted=False)
    scope = Q(appointments__salon=salon)
    if staff is not None:
        from apps.appointments.forms import specialist_booking_customers
        qs = specialist_booking_customers(salon, staff, q)
        scope &= Q(appointments__staff=staff)
    else:
        qs = qs.filter(match)
    qs = qs.annotate(
        picker_last=Max("appointments__start_at", filter=scope),
        picker_visits=Count("appointments", filter=scope & Q(appointments__status=Appointment.Status.COMPLETED)),
        exact_rank=Case(When(exact, then=Value(0)), default=Value(1), output_field=IntegerField()),
    ).order_by("exact_rank", F("picker_last").desc(nulls_last=True), "full_name", "pk")
    rows = list(qs[offset:offset+limit+1])
    from django.utils import timezone
    from apps.core.utils.dates import to_jalali
    return {"results":[{"id":c.pk,"full_name":c.full_name,"phone_display":display_iran_mobile(c.phone),
        "last_visit":to_jalali(timezone.localtime(c.picker_last).date()) if c.picker_last else "",
        "visits":c.picker_visits} for c in rows[:limit]], "has_more":len(rows)>limit, "next_offset":offset+limit}


def search_customers_for_picker(salon, query, *, limit=10):
    return picker_page(salon, query, limit=limit)["results"]


def find_customer_by_phone(salon, phone_e164):
    return Customer.scoped(salon).filter(phone=phone_e164, is_deleted=False).first()
