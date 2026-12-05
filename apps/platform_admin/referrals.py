"""Referral evidence, separate from campaign attribution; never pays rewards."""
from datetime import datetime, timedelta
import re
from secrets import token_hex
from django import forms
from urllib.parse import urlencode
from django.db.models import Subquery, IntegerField, Value
from django.db.models.functions import Coalesce
from django.db import transaction
from django.db.models import Exists, OuterRef, F, Count, Q, Sum
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import ReferralCode, ReferralRegistration, PlatformSubscriptionOrder
from apps.salons.models import Salon, SalonMembership

KEY = "beautyos_referral_touch"
WINDOW = timedelta(days=30)


def valid_touch(data, now):
    try:
        at = datetime.fromisoformat(data["at"])
        return at if timezone.is_aware(at) and now-WINDOW <= at <= now else None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def capture_referral_touch(request):
    now = timezone.now()
    if valid_touch(request.session.get(KEY), now):
        return
    code = request.GET.get("ref", "")
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", code):
        return
    ref = ReferralCode.objects.filter(code=code, is_active=True, salon__is_active=True).first()
    if ref:
        request.session[KEY] = {"code": ref.code, "at": now.isoformat()}


def capture_referral_registration(*, request, salon, user):
    data = request.session.get(KEY)
    at = valid_touch(data, timezone.now())
    if at is None:
        return None
    ref = ReferralCode.objects.filter(code=data.get("code"), is_active=True, salon__is_active=True).first()
    if not ref or ref.salon_id == salon.pk:
        return None
    if SalonMembership.objects.filter(salon_id=ref.salon_id, user=user).exists():
        return None
    record, _ = ReferralRegistration.objects.get_or_create(salon=salon, defaults={
        "code": ref, "touched_at": at, "reward_toman": ref.reward_toman,
    })
    return record


def eligible_orders():
    # Full refund or zero-price order is not evidence of a net paid acquisition.
    from apps.platform_admin.models import PlatformRefund
    from django.db.models import Subquery, BigIntegerField, Value
    from django.db.models.functions import Coalesce
    refund = PlatformRefund.objects.filter(order_id=OuterRef("pk")).order_by().values("order_id").annotate(total=Sum("amount_toman"))
    return PlatformSubscriptionOrder.objects.filter(status="verified", verified_at__lte=timezone.now()).annotate(
        refunded=Coalesce(Subquery(refund.values("total")[:1], output_field=BigIntegerField()), Value(0, output_field=BigIntegerField()))
    ).filter(amount_toman__gt=F("refunded"))


def referral_rows():
    return ReferralRegistration.objects.select_related("code__salon", "salon").annotate(
        paid=Exists(eligible_orders().filter(salon_id=OuterRef("salon_id"), verified_at__gte=OuterRef("created_at"))))


class CodeForm(forms.Form):
    salon = forms.ModelChoiceField(queryset=Salon.objects.filter(is_active=True, platform_referral_code__isnull=True), label="سالن معرفی‌کننده")
    reward_toman = forms.IntegerField(min_value=0, max_value=10**12, label="پاداش پیشنهادی (تومان)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["salon"].empty_label = "انتخاب سالن"
        for field in self.fields.values():
            field.error_messages.update(required="تکمیل این فیلد الزامی است.", invalid="مقدار معتبر نیست.")


@platform_required
@require_http_methods(["GET", "POST"])
def desk(request):
    form = CodeForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            salon = Salon.objects.select_for_update().get(pk=form.cleaned_data["salon"].pk)
            ReferralCode.objects.get_or_create(salon=salon, defaults={
                "code": token_hex(12), "reward_toman": form.cleaned_data["reward_toman"]})
        return redirect(reverse("platform_admin:referrals")+"?tab=codes")
    rows = referral_rows()
    summary = rows.aggregate(total=Count("pk"), buyers=Count("pk", filter=Q(paid=True)),
        approved=Count("pk", filter=Q(decision="approved")), pending=Count("pk", filter=Q(decision="pending", paid=True)),
        rejected=Count("pk", filter=Q(decision="rejected")),
        recheck=Count("pk", filter=Q(decision="approved", paid=False)))
    codes = ReferralCode.objects.select_related("salon").annotate(total=Count("registrations"))
    buyers = rows.filter(code_id=OuterRef("pk"), paid=True).order_by().values("code_id").annotate(n=Count("pk"))
    codes = codes.annotate(buyers=Coalesce(Subquery(buyers.values("n")[:1], output_field=IntegerField()), Value(0)))
    summary["active"] = codes.filter(is_active=True, salon__is_active=True).count()
    summary["rate"] = round(100 * summary["buyers"] / summary["total"], 1) if summary["total"] else None
    top = list(codes.filter(buyers__gt=0).order_by("-buyers", "-total", "pk")[:5])
    tab = request.GET.get("tab", "overview")
    if tab not in ("overview", "codes", "registrations", "rewards"): tab = "overview"
    layout = "grid" if request.GET.get("layout") == "grid" else "table"
    q = request.GET.get("q", "").strip()[:120]
    state = request.GET.get("state", "")
    if tab == "codes":
        if state == "active": codes = codes.filter(is_active=True, salon__is_active=True)
        elif state == "disabled": codes = codes.filter(Q(is_active=False) | Q(salon__is_active=False))
        else: state = ""
        if q: codes = codes.filter(Q(code__icontains=q) | Q(salon__name__icontains=q))
    else:
        rules = {"pending": Q(decision="pending", paid=True), "approved": Q(decision="approved"),
                 "rejected": Q(decision="rejected"), "recheck": Q(decision="approved", paid=False),
                 "paid": Q(paid=True), "unpaid": Q(paid=False)}
        if tab == "rewards" and not state: state = "pending"
        if state in rules: rows = rows.filter(rules[state])
        else: state = ""
        if q: rows = rows.filter(Q(salon__name__icontains=q) | Q(code__salon__name__icontains=q) | Q(code__code__icontains=q))
    code_page = Paginator(codes.order_by("-created_at", "-pk"), 25).get_page(request.GET.get("codes_page"))
    for item in code_page:
        item.rate = round(100*item.buyers/item.total, 1) if item.total else None
    detail = None
    raw = request.GET.get("review", "")
    if raw.isascii() and raw.isdigit() and len(raw)<18:
        detail = get_object_or_404(referral_rows().select_related("reviewed_by"), pk=int(raw))
    return render(request, "platform_admin/referrals.html", {"form": form, "summary": summary,
        "codes": code_page, "page": Paginator(rows.order_by("-created_at","-pk"),25).get_page(request.GET.get("page")),
        "landing": request.build_absolute_uri(reverse("website:home")), "top": top,
        "tab": tab, "layout": layout, "q": q, "state": state, "detail": detail,
        "query": urlencode(dict(tab=tab,layout=layout,q=q,state=state)),
        "show_form": request.method=="POST" or request.GET.get("new")=="1"})


@platform_required
@require_POST
@transaction.atomic
def toggle(request, pk):
    code = get_object_or_404(ReferralCode.objects.select_for_update(), pk=pk)
    active = request.POST.get("active")
    if active not in ("0", "1"):
        return HttpResponseBadRequest("وضعیت نامعتبر است.")
    code.is_active = active == "1"
    code.save(update_fields=["is_active", "updated_at"])
    return redirect("platform_admin:referrals")


@platform_required
@require_POST
@transaction.atomic
def review(request, pk):
    row = get_object_or_404(ReferralRegistration.objects.select_for_update(), pk=pk)
    if row.decision != "pending":
        return redirect("platform_admin:referrals")
    decision = request.POST.get("decision")
    note = request.POST.get("note", "").strip()
    if decision not in ("approved", "rejected") or not 5 <= len(note) <= 300:
        return HttpResponseBadRequest("تصمیم و دلیل معتبر الزامی است.")
    if decision == "approved" and not eligible_orders().filter(salon_id=row.salon_id, verified_at__gte=row.created_at).exists():
        return HttpResponseBadRequest("خرید معتبر برای تأیید پاداش وجود ندارد.")
    row.decision = decision
    row.review_note = note
    row.reviewed_by = request.user
    row.reviewed_at = timezone.now()
    row.save(update_fields=["decision", "review_note", "reviewed_by", "reviewed_at", "updated_at"])
    return redirect("platform_admin:referrals")
