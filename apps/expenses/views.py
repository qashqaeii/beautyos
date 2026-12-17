from django.contrib import messages
from django.db import transaction
from django.db.models import Sum, Q, Value, CharField
from django.db.models.functions import Concat, Coalesce, NullIf, TruncDate
from django.core.paginator import Paginator
from datetime import date, timedelta
from django.http import HttpResponse
import csv
from apps.finance.models import AccountMovement
from urllib.parse import urlencode
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.core.utils.dates import jalali_month_bounds, to_jalali
from apps.dashboard.role_services import day_bounds
from apps.expenses.forms import ExpenseForm
from apps.expenses.models import Expense
from apps.commissions.models import CommissionSettlement
from apps.finance.models import Payment
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership
from apps.salons.permissions_policy import P_EXPENSE_MANAGE, require_permission
from apps.salons.entitlements import entitlements_for


@salon_required
@require_permission(P_EXPENSE_MANAGE)
def overview(request):
    return _overview(request, open_modal=request.GET.get("expense") == "1")


GUEST_COMMISSION_CATEGORY = "guest_commission"
GUEST_COMMISSION_LABEL = "پورسانت متخصص مهمان"


def _guest_settlements(salon, first, last):
    # CommissionSettlement is already a cash-out source in the financial ledger.
    # Project it into the expense directory; never create another Expense or
    # another account movement for the same payment (accrual would double count).
    return CommissionSettlement.scoped(salon).filter(
        staff__salon=salon, staff__guest__salon=salon,
        settled_at__date__range=(first, last),
    )


def _overview(request, *, form=None, open_modal=False, status=200, query=None):
    query = request.GET if query is None else query
    q = query.get("q", "").strip()[:100]
    today = timezone.localdate()
    try:
        selected_day = date.fromisoformat(query.get("day", ""))
        if not 1800 <= selected_day.year <= 2200:
            selected_day = today
    except (ValueError, TypeError):
        selected_day = today
    month_start, month_end = jalali_month_bounds(selected_day)
    start, _ = day_bounds(month_start)
    _, end = day_bounds(month_end)
    expenses = Expense.scoped(request.salon).filter(expense_date__range=(month_start, month_end)).order_by("-expense_date", "-pk")
    guest_commissions = _guest_settlements(request.salon, month_start, month_end)
    guest_total = guest_commissions.aggregate(t=Sum("amount_toman"))["t"] or 0
    expense_total = (expenses.aggregate(t=Sum("amount_toman"))["t"] or 0) + guest_total
    categories = [*Expense.Category.choices, (GUEST_COMMISSION_CATEGORY, GUEST_COMMISSION_LABEL)]
    labels = dict(categories)
    revenue_total = (
        Payment.scoped(request.salon)
        .filter(created_at__gte=start, created_at__lt=end, paid_amount_toman__gt=0)
        .exclude(status=Payment.Status.REFUNDED)
        .aggregate(t=Sum("paid_amount_toman"))["t"]
        or 0
    )
    category = query.get("category", "")
    if category not in labels:
        category = ""
    listed = expenses.order_by()
    commissions = guest_commissions.order_by().annotate(
        expense_date=TruncDate("settled_at"),
        description=Concat(Value("تسویه پورسانت: "),
            Coalesce(NullIf("staff__display_name", Value("")), "staff__guest__name"),
            output_field=CharField()),
        category=Value(GUEST_COMMISSION_CATEGORY, output_field=CharField()),
        source_kind=Value("commission", output_field=CharField()),
    )
    if category:
        listed = listed.none() if category == GUEST_COMMISSION_CATEGORY else listed.filter(category=category)
        if category != GUEST_COMMISSION_CATEGORY:
            commissions = commissions.none()
    if q:
        matching = [key for key, label in categories if q.casefold() in label.casefold()]
        listed = listed.filter(Q(description__icontains=q) | Q(category__in=matching))
        if GUEST_COMMISSION_CATEGORY not in matching:
            commissions = commissions.filter(Q(description__icontains=q) | Q(note__icontains=q))
    fields = ("pk", "amount_toman", "expense_date", "description", "category", "source_kind")
    listed = listed.annotate(source_kind=Value("expense", output_field=CharField())).values(*fields).union(
        commissions.values(*fields), all=True).order_by("-expense_date", "-pk", "source_kind")
    filter_query = urlencode({"day": selected_day.isoformat(), "q": q, "category": category})
    if query.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="expenses.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["دسته‌بندی", "تاریخ", "مبلغ (تومان)", "توضیح"])
        for e in listed.iterator():
            description = e["description"]
            if description.lstrip().startswith(("=", "+", "-", "@")):
                description = "'" + description
            writer.writerow([labels[e["category"]], to_jalali(e["expense_date"]), e["amount_toman"], description])
        return response
    expense_page = Paginator(listed, 5).get_page(query.get("page", 1))
    posted = {(m.source_kind, m.source_id): m for m in AccountMovement.scoped(request.salon).filter(
        Q(source_kind="expense", source_id__in=[e["pk"] for e in expense_page if e["source_kind"] == "expense"]) |
        Q(source_kind="commission", source_id__in=[e["pk"] for e in expense_page if e["source_kind"] == "commission"])
    ).select_related("from_account")}
    for e in expense_page:
        e["posted"] = posted.get((e["source_kind"], e["pk"]))
        e["category_label"] = labels[e["category"]]
    breakdown = [{"label": labels.get(row["category"], "سایر"), "total": row["total"], "percent": round(row["total"] * 100 / expense_total, 1) if expense_total else 0} for row in expenses.values("category").annotate(total=Sum("amount_toman")).order_by("-total")]
    if guest_total:
        breakdown.append({"label": GUEST_COMMISSION_LABEL, "total": guest_total, "percent": round(guest_total * 100 / expense_total, 1) if expense_total else 0})
    breakdown.sort(key=lambda row: -row["total"])
    prev_start, prev_end = jalali_month_bounds(month_start - timedelta(days=1))
    previous_total = (Expense.scoped(request.salon).filter(expense_date__range=(prev_start, prev_end)).aggregate(t=Sum("amount_toman"))["t"] or 0) + (_guest_settlements(request.salon, prev_start, prev_end).aggregate(t=Sum("amount_toman"))["t"] or 0)
    return render(
        request,
        "expenses/overview.html",
        {
            "expense_form": form if form is not None else ExpenseForm(initial={"expense_date": timezone.localdate()}),
            "expense_modal_open": open_modal,
            "solo_finance": entitlements_for(request.salon).is_solo,
            "expense_return_url": reverse("expenses:overview") + "?" + filter_query,
            "expenses": expense_page,
            "expense_page": expense_page,
            "expense_count": expenses.count() + guest_commissions.count(), "category": category, "categories": categories,
            "breakdown": breakdown, "previous_total": previous_total, "filter_query": filter_query,
            "q": q,
            "selected_day": selected_day,
            "day_jalali": to_jalali(selected_day),
            "month_label": to_jalali(month_start)[:7],
            "expense_total": expense_total,
            "revenue_total": revenue_total,
            "operating_estimate": revenue_total - expense_total,
        },
        status=status,
    )


@salon_required
@require_permission(P_EXPENSE_MANAGE)
def create(request):
    if request.method == "GET":
        return redirect(reverse("expenses:overview") + "?expense=1")
    form = ExpenseForm(request.POST)
    from django.utils.http import url_has_allowed_host_and_scheme
    from urllib.parse import urlsplit
    target = request.POST.get("next", "")
    if not target.startswith("/") or target.startswith("//") or not url_has_allowed_host_and_scheme(target, allowed_hosts=set()) or urlsplit(target).path not in (reverse("finance:overview"), reverse("expenses:overview")):
        target = reverse("expenses:overview")
    if request.method == "POST" and form.is_valid():
        expense = form.save(commit=False)
        expense.salon = request.salon
        with transaction.atomic():
            expense.save()
            AuditLog.objects.create(salon=request.salon, actor=request.user, action=AuditLog.Action.CREATE,
                entity_type="expense", entity_id=str(expense.pk), message="ثبت هزینه سالن",
                metadata={"amount_toman": expense.amount_toman, "category": expense.category})
        messages.success(request, "هزینه ثبت شد.")
        return redirect(target)
    if urlsplit(target).path == reverse("finance:overview"):
        from django.http import QueryDict
        from apps.finance.views import _finance_overview_context
        from django.core.exceptions import PermissionDenied
        try:
            ctx = _finance_overview_context(request, get_query=QueryDict(urlsplit(target).query))
        except PermissionDenied:
            pass
        else:
            ctx.update(expense_form=form, expense_modal_open=True, expense_return_url=target)
            return render(request, "finance/overview.html", ctx, status=400)
    from django.http import QueryDict
    return _overview(request, form=form, open_modal=True, status=400, query=QueryDict(urlsplit(target).query))

