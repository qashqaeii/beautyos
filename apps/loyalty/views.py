from django.contrib import messages
from django.db import transaction
from django.views.decorators.http import require_http_methods
from apps.audit.models import AuditLog
from django.db.models import Q
from django.core.paginator import Paginator
from django.http import HttpResponse
from urllib.parse import urlencode
import csv
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.loyalty.forms import LoyaltyAdjustForm, LoyaltyPolicyForm
from apps.loyalty.models import LoyaltyAccount, LoyaltyPolicy, LoyaltyTransaction, ledger_adjust_points, transaction_signed_points
from apps.loyalty.services import loyalty_overview_stats, sync_account_tier, tier_count_rows
from apps.loyalty.tiers import LOYALTY_TIERS, next_tier_progress, tier_for_points
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_LOYALTY_MANAGE, require_permission


def _enrich_account(account: LoyaltyAccount) -> dict:
    tier = tier_for_points(account.points_balance)
    nxt, into, span = next_tier_progress(account.points_balance)
    return {
        "account": account,
        "tier": tier,
        "next_tier": nxt,
        "progress_into": into,
        "progress_span": span,
        "progress_pct": int(100 * into / span) if span else 100,
    }


@salon_required
@require_permission(P_LOYALTY_MANAGE)
def overview(request):
    salon = request.salon
    q = (request.GET.get("q") or "").strip()

    if request.method == "POST" and request.POST.get("action") == "adjust":
        form = LoyaltyAdjustForm(salon=salon, data=request.POST)
        if form.is_valid():
            customer = form.cleaned_data["customer"]
            delta = form.cleaned_data["points_delta"]
            note = form.cleaned_data["note"]
            try:
                with transaction.atomic():
                    from apps.salons.models import Salon
                    Salon.objects.select_for_update().get(pk=salon.pk)
                    key = form.cleaned_data.get("request_key")
                    if key and AuditLog.objects.filter(salon=salon, entity_type="loyalty_transaction", metadata__request_key=str(key)).exists():
                        messages.info(request, "این تغییر امتیاز قبلاً ثبت شده است.")
                        return redirect("loyalty:overview")
                    tx = ledger_adjust_points(salon=salon, customer=customer, points_delta=delta, note=note)
                    AuditLog.objects.create(salon=salon, actor=request.user, action=AuditLog.Action.CREATE, entity_type="loyalty_transaction", entity_id=str(tx.pk), message="اصلاح دستی امتیاز", metadata={"delta":delta,"request_key":str(key) if key else None})
                messages.success(request, "امتیاز مشتری به‌روزرسانی شد.")
            except ValueError as exc:
                messages.error(request, "امتیاز کافی نیست." if "insufficient" in str(exc) else "مقدار امتیاز نامعتبر است.")
            from urllib.parse import urlencode
            return redirect(reverse("loyalty:overview") + ("?"+urlencode({"q":q}) if q else ""))
    else:
        form = LoyaltyAdjustForm(salon=salon)

    return _render_overview(request, form)


def _policy_form(salon, data=None):
    policy=LoyaltyPolicy.scoped(salon).first()
    initial={key:getattr(policy or LoyaltyPolicy(),key) for key in ("enabled","spend_per_point_toman","visit_points","birthday_points","referral_points")}
    return policy, LoyaltyPolicyForm(data,initial=initial)


def _render_overview(request, form=None, policy_form=None):
    salon=request.salon
    q=(request.GET.get("q") or "").strip()[:100]
    if form is None:
        form=LoyaltyAdjustForm(salon=salon)
    policy,default_policy_form=_policy_form(salon)
    if policy_form is None:
        policy_form=default_policy_form
    stats = loyalty_overview_stats(salon)
    from apps.customers.solo_crm import is_solo_owner
    solo_club_mode = is_solo_owner(request)

    accounts_qs = (
        LoyaltyAccount.scoped(salon)
        .select_related("customer")
        .order_by("-points_balance", "customer__full_name")
    )
    if q:
        accounts_qs = accounts_qs.filter(
            Q(customer__full_name__icontains=q) | Q(customer__phone__icontains=q)
        )

    tier_key = request.GET.get("tier", "")
    tiers = list(LOYALTY_TIERS)
    selected = next((tier for tier in tiers if tier.key == tier_key), None)
    if selected:
        accounts_qs = accounts_qs.filter(points_balance__gte=selected.min_points)
        higher = [tier.min_points for tier in tiers if tier.min_points > selected.min_points]
        if higher:
            accounts_qs = accounts_qs.filter(points_balance__lt=min(higher))
    else:
        tier_key = ""
    accounts_qs = accounts_qs.order_by("-points_balance", "customer__full_name", "pk")
    filter_query = urlencode({"q": q, "tier": tier_key})
    if request.method == "GET" and request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="loyalty-members.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(["عضو", "موبایل", "سطح", "امتیاز", "مراجعات"])
        def safe(value):
            value = str(value or "")
            return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
        for acc in accounts_qs.iterator():
            writer.writerow([safe(acc.customer.full_name), safe(acc.customer.phone), tier_for_points(acc.points_balance).label_fa, acc.points_balance, acc.customer.total_visits])
        return response
    page = Paginator(accounts_qs, 8).get_page(request.GET.get("page"))
    members = [_enrich_account(acc) for acc in page]
    for row in members:
        acc = row["account"]
        row["rank"] = 1 + LoyaltyAccount.scoped(salon).filter(Q(points_balance__gt=acc.points_balance) | Q(points_balance=acc.points_balance, customer__full_name__lt=acc.customer.full_name) | Q(points_balance=acc.points_balance, customer__full_name=acc.customer.full_name, pk__lt=acc.pk)).count()
        row["remaining"] = max(0, row["next_tier"].min_points - row["account"].points_balance) if row["next_tier"] else 0

    recent_transactions = (
        LoyaltyTransaction.scoped(salon)
        .select_related("account__customer")
        .order_by("-created_at")[:20]
    )
    recent_rows = []
    for tx in recent_transactions:
        recent_rows.append(
            {
                "tx": tx,
                "signed_points": transaction_signed_points(tx),
                "tier": tier_for_points(tx.account.points_balance),
            }
        )

    rules = [
        {"label": tier.label_fa, "min_points": tier.min_points}
        for tier in reversed(LOYALTY_TIERS)
    ]

    return render(
        request,
        "loyalty/overview.html",
        {
            "stats": stats,
            "solo_club_mode": solo_club_mode,
            "policy": policy,
            "policy_form": policy_form,
            "tier_rows": tier_count_rows(stats),
            "members": members,
            "member_count": len(members),
            "member_page": page, "tier_filter": tier_key, "filter_query": filter_query, "tier_choices": tiers,
            "total_members": stats.member_count,
            "recent_rows": recent_rows,
            "rules": rules,
            "search_q": q,
            "adjust_form": form,
            "adjust_open": form.is_bound,
        },
    )


@salon_required
@require_permission(P_LOYALTY_MANAGE)
def member_detail(request, pk: int):
    salon = request.salon
    account = get_object_or_404(
        LoyaltyAccount.scoped(salon).select_related("customer"),
        pk=pk,
    )
    ctx = _enrich_account(account)
    transactions = account.transactions.filter(salon=salon).order_by("-created_at")[:100]
    tx_rows = [{"tx": tx, "signed_points": transaction_signed_points(tx)} for tx in transactions]
    return render(
        request,
        "loyalty/member_detail.html",
        {
            **ctx,
            "tx_rows": tx_rows,
        },
    )


@salon_required
@require_permission(P_LOYALTY_MANAGE)
@require_http_methods(["GET","POST"])
def program_settings(request):
    salon=request.salon
    policy,form=_policy_form(salon, request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            row,_=LoyaltyPolicy.objects.select_for_update().get_or_create(salon=salon)
            for key,value in form.cleaned_data.items():
                setattr(row,key,value)
            row.save()
            AuditLog.objects.create(salon=salon,actor=request.user,action=AuditLog.Action.UPDATE,
                entity_type="loyalty_policy",entity_id=str(row.pk),message="تنظیم برنامه وفاداری",metadata=form.cleaned_data)
        messages.success(request,"تنظیمات باشگاه ذخیره شد.")
        return redirect("loyalty:overview")
    if request.method=="POST" and request.POST.get("origin")=="overview":
        return _render_overview(request,policy_form=form)
    return render(request,"loyalty/program_settings.html",{"form":form})
