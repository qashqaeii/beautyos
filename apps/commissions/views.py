from datetime import date
from django.core.paginator import Paginator
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import F, Sum, Q
from django.db import transaction
from apps.salons.models import Salon
from django.http import HttpResponse
from urllib.parse import urlencode
import csv
from django.shortcuts import get_object_or_404, redirect, render

from apps.commissions.forms import CommissionRuleForm, SettlementForm
from apps.commissions.models import CommissionEntry, CommissionRule, CommissionSettlement
from apps.commissions.services import create_settlement, staff_outstanding_commission
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions import require_role
from apps.salons.permissions_policy import P_COMMISSION_MANAGE, require_permission
from apps.staff.models import StaffProfile


@salon_required
@require_role(SalonMembership.Role.MANAGER)
def overview(request):
    from apps.core.utils.dates import jalali_month_bounds, to_jalali
    from django.utils import timezone
    staff_list = StaffProfile.scoped(request.salon).order_by("display_name")
    staff_id = request.GET.get("staff", "")
    selected = staff_list.filter(pk=staff_id).first() if staff_id.isascii() and staff_id.isdigit() and len(staff_id) < 19 else None
    base = CommissionEntry.scoped(request.salon)
    payments = CommissionSettlement.scoped(request.salon)
    if selected:
        base = base.filter(staff=selected)
        payments = payments.filter(staff=selected)
    # All-time payable balance is computed per specialist, as in settlement service.
    balances = list(base.filter(status=CommissionEntry.Status.RECOGNIZED)
        .values("staff_id", "staff__display_name")
        .annotate(total=Sum(F("commission_amount_toman") - F("settled_amount_toman")))
        .filter(total__gt=0).order_by("-total"))
    outstanding = sum(row["total"] for row in balances)
    paid = payments.aggregate(total=Sum("amount_toman"))["total"] or 0
    try:
        day = date.fromisoformat(request.GET.get("day", ""))
        if not 1800 <= day.year <= 2200:
            raise ValueError
    except ValueError:
        day = None
    entries = base.select_related("staff", "appointment__service").order_by("-created_at", "-pk")
    if day:
        first, last = jalali_month_bounds(day)
        entries = entries.filter(created_at__date__range=(first, last))
    status = request.GET.get("status", "")
    if status in CommissionEntry.Status.values:
        entries = entries.filter(status=status)
    else:
        status = ""
    q = request.GET.get("q", "").strip()[:100]
    if q:
        entries = entries.filter(Q(staff__display_name__icontains=q) | Q(appointment__service__name__icontains=q))
    filter_query = urlencode({"staff": selected.pk if selected else "", "status": status, "day": day.isoformat() if day else "", "q": q})
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="commissions.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["متخصص", "خدمت", "تاریخ", "مبنای محاسبه", "پورسانت", "تسویه‌شده", "وضعیت"])
        def safe(value):
            value = str(value or "")
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
        for entry in entries.iterator():
            writer.writerow([safe(entry.staff.display_name), safe(entry.appointment.service.name if entry.appointment_id else ""), to_jalali(timezone.localdate(entry.created_at)), entry.base_amount_toman, entry.commission_amount_toman, entry.settled_amount_toman, entry.get_status_display()])
        return response
    page = Paginator(entries, 5).get_page(request.GET.get("page"))
    from apps.finance.models import AccountMovement
    history = list(payments.select_related("staff").order_by("-settled_at", "-pk")[:30])
    posted = dict(AccountMovement.scoped(request.salon).filter(source_kind="commission", source_id__in=[row.pk for row in history]).values_list("source_id", "from_account__name"))
    for row in history:
        row.account_name = posted.get(row.pk)
    for row in balances:
        row["staff_id"] = int(row["staff_id"])
    return render(request, "commissions/overview.html", {
        "entries": page, "by_staff": balances, "staff_list": staff_list,
        "selected_staff": selected, "selected_status": status,
        "statuses": CommissionEntry.Status.choices, "selected_day": day,
        "day_jalali": to_jalali(day) if day else "",
        "paid": paid, "outstanding": outstanding,
        "total": paid + outstanding, "q": q, "filter_query": filter_query,
        "balance_count": len(balances), "payment_history": history, "debt_today": timezone.localdate(),
    })


@salon_required
@require_permission(P_COMMISSION_MANAGE)
def rules_list(request):
    rules = CommissionRule.scoped(request.salon).select_related("staff", "service").order_by("-created_at")
    return render(request, "commissions/rules.html", {"rules": rules})


@salon_required
@require_permission(P_COMMISSION_MANAGE)
def rule_create(request):
    form = CommissionRuleForm(request.POST or None, salon=request.salon)
    if request.method == "POST":
        with transaction.atomic():
            Salon.objects.select_for_update().get(pk=request.salon.pk)
            if form.is_valid():
                rule = form.save(commit=False)
                rule.salon = request.salon
                rule.save()
                messages.success(request, "قانون پورسانت ذخیره شد.")
                return redirect("commissions:rules")
    staff_services = {str(staff.pk): [str(service.pk) for service in staff.services.all() if service.salon_id == request.salon.pk] for staff in form.fields["staff"].queryset.prefetch_related("services")}
    service_prices = {str(service.pk): str(service.price_toman) for service in form.fields["service"].queryset}
    return render(request, "commissions/rule_form.html", {"form": form, "staff_services": staff_services, "service_prices": service_prices}, status=400 if request.method == "POST" else 200)


@salon_required
@require_role(SalonMembership.Role.MANAGER)
def settle_staff(request, staff_id):
    staff = get_object_or_404(StaffProfile, pk=staff_id, salon=request.salon)
    outstanding = staff_outstanding_commission(salon=request.salon, staff=staff)
    form = SettlementForm(request.POST or None, initial={"amount_toman": outstanding})
    if request.method == "POST" and form.is_valid():
        try:
            create_settlement(
                request.salon,
                staff,
                form.cleaned_data["amount_toman"],
                form.cleaned_data.get("note", ""),
            )
        except ValidationError as exc:
            msg = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            form.add_error("amount_toman", msg)
        else:
            messages.success(request, "تسویه پورسانت ثبت شد.")
            return redirect("commissions:overview")
    return render(
        request,
        "commissions/settle.html",
        {"form": form, "staff": staff, "outstanding": outstanding},
    )
