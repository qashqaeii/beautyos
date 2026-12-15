from datetime import date
from django.core.paginator import Paginator
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import F, Sum, Q, Value, Max
from django.db.models.functions import Replace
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
    panel = request.GET.get("panel", "entries" if request.GET.get("export") == "csv" or "status" in request.GET and request.GET.get("status") else "balances")
    if panel not in ("entries", "balances", "payments"):
        panel = "balances"
    from apps.services.models import Service
    from apps.finance.models import AccountMovement, FinancialAccount
    service_list = Service.scoped(request.salon).order_by("name")
    account_list = FinancialAccount.scoped(request.salon).order_by("name")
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
    if day and panel == "entries":
        first, last = jalali_month_bounds(day)
        entries = entries.filter(created_at__date__range=(first, last))
    status = request.GET.get("status", "")
    if panel == "entries" and status in CommissionEntry.Status.values:
        entries = entries.filter(status=status)
    else:
        status = ""
    q = request.GET.get("q", "").strip()[:100]
    if q and panel == "entries":
        replacements=(("ي","ی"),("ى","ی"),("ك","ک"),("‌",""),("ـ",""),(" ",""))
        def normalized(field):
            expr=F(field)
            for old,new in replacements:
                expr=Replace(expr,Value(old),Value(new))
            return expr
        entries=entries.alias(search_staff=normalized("staff__display_name"),search_service=normalized("appointment__service__name"))
        for word in q.replace("‌"," ").split()[:8]:
            for old,new in replacements:
                word=word.replace(old,new)
            if word:
                entries=entries.filter(Q(search_staff__icontains=word)|Q(search_service__icontains=word))
    service_key = request.GET.get("service", "")
    service = service_list.filter(pk=service_key).first() if panel == "entries" and service_key.isascii() and service_key.isdigit() and len(service_key) < 19 else None
    if service:
        entries = entries.filter(appointment__service=service)
    account_key = request.GET.get("account", "")
    account = account_list.filter(pk=account_key).first() if panel == "payments" and account_key.isascii() and account_key.isdigit() and len(account_key) < 19 else None
    sort = request.GET.get("sort", "highest")
    if sort not in ("highest", "lowest", "name"):
        sort = "highest"
    balance_count = len(balances)
    def normalize(value):
        return value.translate(str.maketrans({"ي":"ی","ى":"ی","ك":"ک","‌":None,"ـ":None," ":None})).casefold()
    if panel == "balances" and q:
        balances = [row for row in balances if all(normalize(word) in normalize(row["staff__display_name"]) for word in q.replace("‌"," ").split()[:8])]
    if panel == "balances":
        if sort == "lowest":
            balances.sort(key=lambda row: (row["total"], row["staff_id"]))
        elif sort == "name":
            balances.sort(key=lambda row: (normalize(row["staff__display_name"]), row["staff_id"]))
        else:
            balances.sort(key=lambda row: (-row["total"], row["staff_id"]))
    filter_query = urlencode({"staff": selected.pk if selected else "", "status": status, "day": day.isoformat() if day and panel != "balances" else "", "q": q if panel != "payments" else "", "service": service.pk if service else "", "account": account.pk if account else "", "sort": sort})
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
    page = Paginator(entries, 10).get_page(request.GET.get("page"))
    balance_page=Paginator(balances,10).get_page(request.GET.get("balance_page"))
    paid_by_staff={row["staff_id"]:row for row in payments.values("staff_id").annotate(paid=Sum("amount_toman"),last_paid=Max("settled_at"))}
    for row in balances:
        info=paid_by_staff.get(row["staff_id"],{})
        row["paid"]=info.get("paid") or 0
        row["last_paid"]=info.get("last_paid")
        row["total_commission"]=row["paid"]+row["total"]
    history_payments = payments
    if panel == "payments" and day:
        first, last = jalali_month_bounds(day)
        history_payments = history_payments.filter(settled_at__date__range=(first,last))
    if account:
        history_payments = history_payments.filter(pk__in=AccountMovement.scoped(request.salon).filter(source_kind="commission",from_account=account).values("source_id"))
    history_page=Paginator(history_payments.select_related("staff").order_by("-settled_at","-pk"),10).get_page(request.GET.get("history_page"))
    history=list(history_page)
    posted = dict(AccountMovement.scoped(request.salon).filter(source_kind="commission", source_id__in=[row.pk for row in history]).values_list("source_id", "from_account__name"))
    for row in history:
        row.account_name = posted.get(row.pk)
    for row in balances:
        row["staff_id"] = int(row["staff_id"])
    return render(request, "commissions/overview.html", {
        "entries": page, "by_staff": balance_page, "staff_list": staff_list,
        "panel":panel,"balance_page":balance_page,"history_page":history_page,
        "service_list":service_list,"selected_service":service,"account_list":account_list,"selected_account":account,"sort":sort,
        "entry_numbers":list(page.paginator.get_elided_page_range(page.number,on_each_side=1,on_ends=1)),
        "balance_numbers":list(balance_page.paginator.get_elided_page_range(balance_page.number,on_each_side=1,on_ends=1)),
        "history_numbers":list(history_page.paginator.get_elided_page_range(history_page.number,on_each_side=1,on_ends=1)),
        "selected_staff": selected, "selected_status": status,
        "statuses": CommissionEntry.Status.choices, "selected_day": day,
        "day_jalali": to_jalali(day) if day else "",
        "paid": paid, "outstanding": outstanding,
        "total": paid + outstanding, "q": q, "filter_query": filter_query,
        "balance_count": balance_count, "payment_history": history, "debt_today": timezone.localdate(),
    })


def _rule_state(rule):
    return {"name": rule.name, "staff_id": rule.staff_id, "service_id": rule.service_id,
            "percent": str(rule.percent) if rule.percent is not None else None,
            "fixed_amount_toman": rule.fixed_amount_toman, "is_active": rule.is_active}


def _rule_audit(request, rule, before=None):
    from apps.audit.models import AuditLog
    AuditLog.objects.create(salon=request.salon, actor=request.user,
        action=AuditLog.Action.CREATE if before is None else AuditLog.Action.UPDATE,
        entity_type="commission_rule", entity_id=str(rule.pk),
        message="ثبت یا تغییر قانون پورسانت", metadata={"before": before, "after": _rule_state(rule)})


@salon_required
@require_permission(P_COMMISSION_MANAGE)
def rules_list(request):
    from django.db.models import Count
    from apps.services.models import Service
    base = CommissionRule.scoped(request.salon)
    stats = base.aggregate(total=Count("pk"), active=Count("pk", filter=Q(is_active=True)),
        inactive=Count("pk", filter=Q(is_active=False)), fixed=Count("pk", filter=Q(fixed_amount_toman__isnull=False)))
    rules = base.select_related("staff", "service").order_by("-created_at", "-pk")
    q = request.GET.get("q", "").strip()[:100]
    status = request.GET.get("status", "")
    staff = request.GET.get("staff", "")
    service = request.GET.get("service", "")
    mode = "table" if request.GET.get("view") == "table" else "card"
    if q:
        replacements = (("ي","ی"),("ى","ی"),("ك","ک"),("‌",""),("ـ",""),(" ",""))
        def normalized(field):
            expr = F(field)
            for old, new in replacements:
                expr = Replace(expr, Value(old), Value(new))
            return expr
        rules = rules.alias(search_rule=normalized("name"), search_staff=normalized("staff__display_name"), search_service=normalized("service__name"))
        for word in q.replace("‌"," ").split()[:8]:
            for old, new in replacements:
                word = word.replace(old,new)
            if word:
                rules = rules.filter(Q(search_rule__icontains=word)|Q(search_staff__icontains=word)|Q(search_service__icontains=word))
    if status in ("active", "inactive"):
        rules = rules.filter(is_active=status=="active")
    for key, value in (("staff", staff), ("service", service)):
        if value == "all":
            rules = rules.filter(**{key+"__isnull": True})
        elif value.isascii() and value.isdecimal() and len(value)<19:
            rules = rules.filter(**{key+"_id": int(value)})
    calculation = request.GET.get("calculation", "")
    if calculation == "percent":
        rules = rules.filter(percent__isnull=False)
    elif calculation == "fixed":
        rules = rules.filter(fixed_amount_toman__isnull=False)
    else:
        calculation = ""
    stats["percent"] = base.filter(percent__isnull=False).count()
    page = Paginator(rules, 6 if mode=="card" else 8).get_page(request.GET.get("page"))
    from apps.audit.models import AuditLog
    rule_ids = [str(rule.pk) for rule in page]
    logs = {}
    for log in AuditLog.objects.filter(salon=request.salon, entity_type="commission_rule", entity_id__in=rule_ids).select_related("actor").order_by("-created_at", "-pk"):
        bucket = logs.setdefault(log.entity_id, [])
        if len(bucket) < 5:
            bucket.append(log)
    for rule in page:
        rule.audit_history = logs.get(str(rule.pk), [])
        rule.priority = 1 if rule.staff_id and rule.service_id else 2 if rule.staff_id else 3 if rule.service_id else 4
        rule.priority_label = ("اختصاصی متخصص و خدمت", "اختصاصی متخصص", "اختصاصی خدمت", "عمومی سالن")[rule.priority-1]
        if rule.percent is not None:
            rule.percent_text = format(rule.percent.normalize(), "f")
            rule.salon_percent = format((100-rule.percent).normalize(), "f")
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("view", None)
    return render(request, "commissions/rules.html", {"rules": page, "stats": stats, "q": q, "status": status,
        "staff_filter": staff, "service_filter": service, "calculation": calculation, "has_filters": bool(q or staff or service or status or calculation), "view_mode": mode, "filter_query": params.urlencode(),
        "staff_list": StaffProfile.scoped(request.salon).order_by("display_name"),
        "service_list": Service.scoped(request.salon).order_by("name")})


def _rule_editor(request, pk=None, duplicate=False):
    from apps.salons.entitlements import entitlements_for
    from django.core.exceptions import PermissionDenied
    if entitlements_for(request.salon).is_solo:
        raise PermissionDenied("تعریف قانون پورسانت تیم در پلن متخصص مستقل در دسترس نیست.")
    source = get_object_or_404(CommissionRule.scoped(request.salon), pk=pk) if pk is not None else None
    instance = source if not duplicate else None
    initial = {}
    if duplicate:
        initial = _rule_state(source)
        initial.update(staff=source.staff_id, service=source.service_id, is_active=False, name=("کپی "+source.name)[:120])
    def build_form(instance):
        form = CommissionRuleForm(request.POST if request.method=="POST" else None,
            salon=request.salon, instance=instance, initial=initial)
        if source and not duplicate:
            # Existing inactive staff/services remain editable, without widening tenant scope.
            from apps.services.models import Service
            form.fields["staff"].queryset = StaffProfile.scoped(request.salon).filter(Q(is_active=True)|Q(pk=source.staff_id))
            form.fields["service"].queryset = Service.scoped(request.salon).filter(Q(is_active=True,is_deleted=False)|Q(pk=source.service_id))
        return form
    form = build_form(instance)
    if request.method == "POST":
        with transaction.atomic():
            Salon.objects.select_for_update().get(pk=request.salon.pk)
            if instance:
                instance = get_object_or_404(CommissionRule.scoped(request.salon).select_for_update(), pk=pk)
                form = build_form(instance)
            before = _rule_state(instance) if instance else None
            if form.is_valid():
                rule = form.save(commit=False)
                rule.salon = request.salon
                rule.save()
                _rule_audit(request, rule, before)
                messages.success(request, "قانون پورسانت ذخیره شد.")
                return redirect("commissions:rules")
    staff_services = {str(staff.pk): [str(service.pk) for service in staff.services.all() if service.salon_id == request.salon.pk] for staff in form.fields["staff"].queryset.prefetch_related("services")}
    service_prices = {str(service.pk): str(service.price_toman) for service in form.fields["service"].queryset}
    return render(request, "commissions/rule_form.html", {"form": form, "staff_services": staff_services, "service_prices": service_prices,
        "editor_title": "تکثیر قانون پورسانت" if duplicate else "ویرایش قانون پورسانت" if source else "قانون جدید پورسانت",
        "rule_action": request.path}, status=400 if request.method=="POST" else 200)


@salon_required
@require_permission(P_COMMISSION_MANAGE)
def rule_create(request):
    return _rule_editor(request)


@salon_required
@require_permission(P_COMMISSION_MANAGE)
def rule_edit(request, pk):
    return _rule_editor(request, pk)


@salon_required
@require_permission(P_COMMISSION_MANAGE)
def rule_duplicate(request, pk):
    return _rule_editor(request, pk, duplicate=True)


from django.views.decorators.http import require_POST


@salon_required
@require_permission(P_COMMISSION_MANAGE)
@require_POST
def rule_toggle(request, pk):
    from apps.salons.entitlements import entitlements_for
    from django.core.exceptions import PermissionDenied
    if entitlements_for(request.salon).is_solo and request.POST.get("active") == "1":
        raise PermissionDenied("فعال‌سازی قانون پورسانت تیم در پلن متخصص مستقل در دسترس نیست.")
    with transaction.atomic():
        Salon.objects.select_for_update().get(pk=request.salon.pk)
        rule = get_object_or_404(CommissionRule.scoped(request.salon).select_for_update(), pk=pk)
        activate = request.POST.get("active") == "1"
        if activate:
            form = CommissionRuleForm({"name": rule.name, "staff": rule.staff_id or "", "service": rule.service_id or "",
                "percent": rule.percent if rule.percent is not None else "", "fixed_amount_toman": rule.fixed_amount_toman if rule.fixed_amount_toman is not None else "",
                "is_active": "on"}, salon=request.salon, instance=rule)
            if not form.is_valid():
                messages.error(request, "فعال‌سازی ممکن نیست: "+"؛ ".join(str(e) for errors in form.errors.values() for e in errors))
                return redirect("commissions:rules")
        before = _rule_state(rule)
        rule.is_active = activate
        rule.save(update_fields=["is_active", "updated_at"])
        _rule_audit(request, rule, before)
        messages.success(request, "وضعیت قانون به‌روزرسانی شد.")
    return redirect("commissions:rules")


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
