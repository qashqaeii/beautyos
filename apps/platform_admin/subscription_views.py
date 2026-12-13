"""Read-only platform subscription inventory. Salon revenue is not SaaS revenue."""
from django.db.models import Count, Q, Sum, OuterRef, Subquery
from math import ceil
from apps.salons.models import Salon
from django.core.paginator import Paginator
from django import forms
from datetime import timedelta
from urllib.parse import urlencode
from django.db import IntegrityError, transaction
from django.views.decorators.http import require_http_methods
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.shortcuts import render, get_object_or_404, redirect

from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalonSubscription, SubscriptionPlan, SubscriptionChangeLog, PlatformSubscriptionOrder
from apps.platform_admin.subscription_health import subscription_health
from apps.platform_admin.subscription_lifecycle import change_subscription


class PlanForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.error_messages.update({"required": "تکمیل این فیلد الزامی است.", "invalid": "مقدار واردشده معتبر نیست.", "min_value": "مقدار کمتر از حد مجاز است.", "max_value": "مقدار بیشتر از حد مجاز است."})
        self.fields["name"].widget.attrs["placeholder"] = "نام پلن"
        self.fields["code"].widget.attrs.update({"placeholder": "professional", "dir": "ltr"})
        self.fields["description"].widget.attrs["placeholder"] = "توضیح کوتاه پلن"
        self.fields["product_tier"].required = False

    def clean_product_tier(self):
        tier = self.cleaned_data["product_tier"] or (self.instance.product_tier if self.instance.pk else SubscriptionPlan.ProductTier.SALON)
        if self.instance.pk and tier != self.instance.product_tier:
            if self.instance.subscriptions.exists() or self.instance.platform_orders.exists():
                raise forms.ValidationError("نوع محصول پلن دارای اشتراک یا سفارش قابل تغییر نیست.")
        return tier

    def clean_code(self):
        code = self.cleaned_data["code"]
        if self.instance.pk and code != self.instance.code:
            raise forms.ValidationError("کد پلن موجود قابل تغییر نیست.")
        return code

    class Meta:
        model = SubscriptionPlan
        fields = ("code", "name", "product_tier", "price_toman", "period_days", "trial_days", "description", "is_active")
        labels = {"product_tier":"نوع محصول", "code":"کد پلن", "name":"نام پلن", "price_toman":"قیمت (تومان)", "period_days":"مدت اعتبار (روز)", "trial_days":"دوره آزمایشی (روز)", "description":"توضیحات", "is_active":"فعال برای فروش"}


class AssignmentForm(forms.Form):
    salon = forms.ModelChoiceField(queryset=Salon.objects.none(), label="سالن")
    plan = forms.ModelChoiceField(queryset=SubscriptionPlan.objects.none(), label="پلن")
    kind = forms.ChoiceField(choices=[("trial","آزمایشی"),("gift","هدیه بدون پرداخت")], label="نوع تخصیص")
    reason = forms.CharField(min_length=8,max_length=250,label="دلیل تخصیص",widget=forms.Textarea(attrs={"rows":2}))

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["salon"].queryset=Salon.objects.filter(platform_subscription__isnull=True).order_by("name","pk")
        self.fields["plan"].queryset=SubscriptionPlan.objects.filter(is_active=True)
        self.fields["salon"].empty_label = "انتخاب سالن"
        self.fields["plan"].empty_label = "انتخاب پلن"
        self.fields["reason"].widget.attrs.update({"placeholder": "دلیل تخصیص را بنویسید (حداقل ۸ نویسه)"})
        for field in self.fields.values():
            field.error_messages["required"] = "تکمیل این فیلد الزامی است."
        for key in ("salon", "plan", "kind"):
            self.fields[key].error_messages["invalid_choice"] = "گزینه انتخاب‌شده معتبر نیست."
        self.fields["reason"].error_messages["min_length"] = "دلیل تخصیص باید حداقل ۸ نویسه باشد."
        self.fields["reason"].error_messages["max_length"] = "دلیل تخصیص نباید بیش از ۲۵۰ نویسه باشد."

    @transaction.atomic
    def assign(self, actor):
        salon=Salon.objects.select_for_update().get(pk=self.cleaned_data["salon"].pk)
        plan=SubscriptionPlan.objects.select_for_update().get(pk=self.cleaned_data["plan"].pk)
        if not plan.is_active or SalonSubscription.objects.filter(salon=salon).exists():
            raise ValidationError("پلن یا سالن دیگر واجد شرایط تخصیص نیست.")
        if PlatformSubscriptionOrder.objects.filter(salon=salon,status=PlatformSubscriptionOrder.Status.PENDING).exists():
            raise ValidationError("ابتدا وضعیت سفارش در انتظار پرداخت را بررسی کنید.")
        if plan.product_tier == "solo":
            from apps.salons.entitlements import validate_solo_eligibility
            try:
                validate_solo_eligibility(salon)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
        trial=self.cleaned_data["kind"]=="trial"
        days=plan.trial_days if trial else plan.period_days
        if not days:
            raise ValidationError("مدت اعتبار این نوع تخصیص در پلن تعریف نشده است.")
        now=timezone.now()
        end=now+timedelta(days=days)
        sub=SalonSubscription(salon=salon,plan=plan,status=SalonSubscription.Status.TRIAL if trial else SalonSubscription.Status.ACTIVE,
            starts_at=now,ends_at=end,trial_ends_at=end if trial else None)
        sub.full_clean()
        sub.save()
        SubscriptionChangeLog.objects.create(subscription=sub,actor=actor,old_status="",new_status=sub.status,
            new_ends_at=end,reason=("تخصیص آزمایشی: " if trial else "تخصیص هدیه: ")+self.cleaned_data["reason"],source="operator")
        return sub


@platform_required
@require_http_methods(["GET","POST"])
def subscriptions(request):
    tabs = [("overview","Subscription Overview","نمای کلی"),("subscriptions","Subscriptions","اشتراک‌ها"),
            ("plans","Pricing Plans","پلن‌ها"),("renewals","Renewal Center","تمدیدها"),
            ("orders","Subscription Orders","سفارش‌ها"),("history","Subscription History","تاریخچه"),("credit","Credit Audit","تطبیق اعتبار")]
    tab = request.GET.get("tab", "subscriptions" if request.GET.get("status") else "overview")
    if tab not in {x[0] for x in tabs}:
        tab = "overview"
    if tab == "credit":
        from apps.platform_admin.credit_workspace import workspace
        return workspace(request, tabs)
    if tab == "history":
        from apps.platform_admin.subscription_audit import audit_workspace
        return audit_workspace(request, tabs)
    if tab == "orders" and request.method == "GET":
        from apps.platform_admin.order_workspace import order_context
        return render(request, "platform_admin/subscriptions.html", {
            "tabs": tabs, "tab": tab, **order_context(request),
        })
    now = timezone.now()
    status = request.GET.get("status", "")
    allowed = dict(SalonSubscription.Status.choices)
    items = SalonSubscription.objects.select_related("salon", "plan").order_by("ends_at", "pk")
    if status in allowed:
        items = items.filter(status=status)
    else:
        status = ""
    q = request.GET.get("q","").strip()[:200]
    if q:
        items = items.filter(Q(salon__name__icontains=q)|Q(plan__name__icontains=q))
    assignment=request.method=="POST" and request.POST.get("action")=="assign"
    assign_form=AssignmentForm(request.POST if assignment else None)
    if assignment:
        tab="subscriptions"
        if assign_form.is_valid():
            try:
                assign_form.assign(request.user)
            except (ValidationError,IntegrityError) as exc:
                assign_form.add_error(None, "؛ ".join(exc.messages) if isinstance(exc,ValidationError) else "تخصیص هم‌زمان انجام شده است.")
            else:
                messages.success(request,"اشتراک بدون ثبت پرداخت تخصیص یافت.")
                return redirect(request.path+"?tab=subscriptions")
    scope=request.GET.get("scope","")
    base=SalonSubscription.objects.all()
    valid=Q(status="active",starts_at__lte=now,ends_at__gt=now)
    trial=Q(status="trial",starts_at__lte=now,ends_at__gt=now,trial_ends_at__gt=now)
    scopes={"active":valid,"trial":trial,"expiring":valid & Q(ends_at__lte=now+timedelta(days=7)),
            "expired":Q(status="expired")|Q(status__in=("active","trial"),ends_at__lte=now)}
    if scope in scopes:
        items=items.filter(scopes[scope])
    elif scope!="unassigned":
        scope=""
    plan_filter=request.GET.get("plan","")
    if plan_filter.isascii() and plan_filter.isdigit() and len(plan_filter)<19:
        items=items.filter(plan_id=int(plan_filter))
    else:
        plan_filter=""
    payment=request.GET.get("payment","")
    latest=PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("salon_id")).order_by("-created_at","-pk")
    items=items.annotate(latest_payment=Subquery(latest.values("status")[:1]))
    if payment in ("pending","verified","canceled"):
        items=items.filter(latest_payment=payment)
    elif payment=="none":
        items=items.filter(latest_payment__isnull=True)
    else:
        payment=""
    sort=request.GET.get("sort","")
    if sort=="latest":
        items=items.order_by("-created_at","-pk")
    elif sort=="expiry_desc":
        items=items.order_by("-ends_at","-pk")
    else:
        sort=""
    unassigned=Salon.objects.filter(platform_subscription__isnull=True).order_by("name","pk")
    operational=[("","Total Subscriptions","کل اشتراک‌ها",base.count(),"credit-card"),
        ("active","Active","فعال و معتبر",base.filter(valid).count(),"badge-check"),
        ("trial","Trial","آزمایشی معتبر",base.filter(trial).count(),"hourglass"),
        ("expiring","Expiring Soon","نزدیک انقضا · ۷ روز",base.filter(scopes["expiring"]).count(),"calendar-clock"),
        ("expired","Expired","منقضی یا پایان اعتبار",base.filter(scopes["expired"]).count(),"calendar-x"),
        ("unassigned","Unsubscribed","بدون اشتراک",unassigned.count(),"store")]
    plans = SubscriptionPlan.objects.annotate(enrolled=Count("subscriptions"), active_enrolled=Count(
        "subscriptions",filter=Q(subscriptions__status=SalonSubscription.Status.ACTIVE,
            subscriptions__starts_at__lte=now,subscriptions__ends_at__gt=now))).order_by("price_toman","pk")
    plan_id = request.POST.get("plan_id","") if request.method=="POST" else request.GET.get("edit","")
    instance = get_object_or_404(SubscriptionPlan, pk=int(plan_id)) if plan_id.isdigit() and int(plan_id)>0 else None
    duplicate_id = request.GET.get("duplicate", "")
    duplicate = get_object_or_404(SubscriptionPlan, pk=int(duplicate_id)) if tab=="plans" and duplicate_id.isascii() and duplicate_id.isdigit() and len(duplicate_id)<19 and not instance and request.method=="GET" else None
    initial = {k:getattr(duplicate,k) for k in ("name","product_tier","price_toman","period_days","trial_days","description")} if duplicate else None
    plan_form = PlanForm(request.POST if request.method=="POST" else None, instance=instance, initial=initial)
    if request.method=="POST" and not assignment:
        tab="plans"
        if plan_form.is_valid():
            try:
                with transaction.atomic():
                    plan_form.save()
            except IntegrityError:
                plan_form.add_error("code","کد پلن تکراری است.")
            else:
                messages.success(request,"پلن ذخیره شد؛ مبلغ سفارش‌های قبلی تغییر نکرد.")
                return redirect(request.path+"?tab=plans")
    orders = PlatformSubscriptionOrder.objects.select_related("salon","plan").order_by("-created_at","-pk")
    verified = orders.filter(status=PlatformSubscriptionOrder.Status.VERIFIED,verified_at__isnull=False,verified_at__lte=now)
    plan_cards = []
    plan_summary = {}
    plan_state = request.GET.get("plan_state", "")
    plan_search = request.GET.get("plan_search", "").strip()[:100]
    if plan_state not in ("active", "inactive"):
        plan_state = ""
    if tab == "plans":
        sales = verified.filter(amount_toman__gt=0).order_by()
        stats = {row["plan_id"]: row for row in sales.values("plan_id").annotate(
            buyers=Count("salon_id", distinct=True), orders=Count("pk"), revenue=Sum("amount_toman"))}
        all_plans = list(plans)
        total_enrolled = sum(p.enrolled for p in all_plans)
        total_revenue = sum(row["revenue"] for row in stats.values())
        best = max(stats.values(), key=lambda row: row["orders"], default=None)
        best_names = [p.name for p in all_plans if best and stats.get(p.pk, {}).get("orders") == best["orders"]]
        plan_summary = {"total":len(all_plans), "active":sum(p.is_active for p in all_plans),
            "buyers":sales.values("salon_id").distinct().count(), "best":" / ".join(best_names) or "—"}
        for p in all_plans:
            row = stats.get(p.pk, {})
            p.sales_orders = row.get("orders",0)
            p.sales_buyers = row.get("buyers",0)
            p.sales_revenue = row.get("revenue",0)
            p.adoption = round(100*p.enrolled/total_enrolled,1) if total_enrolled else None
            p.revenue_share = round(100*p.sales_revenue/total_revenue,1) if total_revenue else None
            if plan_state and p.is_active != (plan_state=="active"):
                continue
            if plan_search and plan_search.casefold() not in (p.name+" "+p.code).casefold():
                continue
            plan_cards.append(p)
    changes = SubscriptionChangeLog.objects.select_related("subscription__salon","actor").order_by("-changed_at","-pk")
    raw = request.GET.get("horizon","7")
    horizon = int(raw) if raw in ("7","14","30") else 7
    health = subscription_health(now=now,horizon_days=horizon)
    renewal = SalonSubscription.objects.filter(status=SalonSubscription.Status.ACTIVE,starts_at__lte=now,
        ends_at__gt=now,ends_at__lte=now+timedelta(days=horizon)).select_related("salon","plan").order_by("ends_at","pk")
    renewal_scope = request.GET.get("renewal_scope", "")
    if renewal_scope not in ("urgent", "high", "medium", "upcoming", "reactivation"):
        renewal_scope = ""
    renewal_summary = {}
    if tab == "renewals":
        eligible = base.filter(valid, plan__is_active=True, plan__price_toman__gt=0)
        # Current list price is a commercial opportunity, not recognized revenue.
        renewal_summary = {
            "opportunities": eligible.filter(ends_at__lte=now+timedelta(days=horizon)).count(),
            "urgent": eligible.filter(ends_at__lte=now+timedelta(days=1)).count(),
            "soon": eligible.filter(ends_at__lte=now+timedelta(days=7)).count(),
            "value": eligible.filter(ends_at__lte=now+timedelta(days=horizon)).aggregate(
                total=Sum("plan__price_toman"))["total"] or 0,
            "reactivation": base.filter(status="expired", ends_at__lte=now,
                plan__is_active=True, plan__price_toman__gt=0).count(),
        }
        windows = {"urgent":(0,1), "high":(1,3), "medium":(3,7), "upcoming":(7,30)}
        renewal = eligible.filter(ends_at__lte=now+timedelta(days=horizon))
        if renewal_scope in windows:
            low, high = windows[renewal_scope]
            renewal = eligible.filter(ends_at__gt=now+timedelta(days=low),
                ends_at__lte=now+timedelta(days=high))
        elif renewal_scope == "reactivation":
            renewal = base.filter(status="expired",ends_at__lte=now,
                plan__is_active=True,plan__price_toman__gt=0)
        if q:
            renewal = renewal.filter(Q(salon__name__icontains=q)|Q(plan__name__icontains=q))
        if plan_filter:
            renewal = renewal.filter(plan_id=int(plan_filter))
        renewal = renewal.select_related("salon","plan").order_by("ends_at","pk")
    querysets={"subscriptions":items,"orders":orders,"history":changes,"renewals":renewal}
    page=Paginator(querysets.get(tab,items),25).get_page(request.GET.get("page"))
    if tab=="renewals":
        for item in page:
            seconds=(item.ends_at-now).total_seconds()
            item.renewal_days=max(0,ceil(seconds/86400))
            item.renewal_priority=("reactivation" if seconds<=0 else "urgent" if seconds<=86400 else "high" if seconds<=3*86400 else "medium" if seconds<=7*86400 else "upcoming")
    if tab=="subscriptions":
        if scope=="unassigned":
            page=Paginator(unassigned.filter(name__icontains=q),25).get_page(request.GET.get("page"))
        else:
            for item in page:
                remaining=max(0,(item.ends_at-now).total_seconds())
                total=(item.ends_at-item.starts_at).total_seconds()
                item.remaining_days=ceil(remaining/86400)
                item.remaining_percent=min(100,max(0,round(100*remaining/total))) if total>0 else 0
                item.validity_label="پایان اعتبار" if not remaining else ("شروع نشده" if item.starts_at>now else "دارای اعتبار زمانی")
    from apps.platform_admin.saas_finance import finance_metrics
    finance=finance_metrics(now=now) if tab=="overview" else {}
    return render(request,"platform_admin/subscriptions.html",{
        "tabs":tabs,"tab":tab,"renewal_summary":renewal_summary,"renewal_scope":renewal_scope,"show_integrity":request.GET.get("integrity")=="1","plan_cards":plan_cards,"plan_summary":plan_summary,"plan_state":plan_state,"plan_search":plan_search,"operational":operational,"scope":scope,"plan_filter":plan_filter,"payment":payment,"sort":sort,
        "assign_form":assign_form,"show_assign":assignment or request.GET.get("assign")=="1","plans":plans,"plan_form":plan_form,"edit_plan":instance,
        "show_plan_form":request.method=="POST" or bool(instance) or bool(duplicate) or request.GET.get("new")=="1",
        "recent_orders":orders[:20],"verified_order_count":verified.count(),
        "verified_revenue_toman":verified.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "health":health,"finance":finance,"recent_changes":changes[:15],"subscriptions":items[:100],
        "status_filter":status,"statuses":allowed.items(),"q":q,"page":page,"horizon":horizon,
        "page_query":urlencode({"tab":tab,"status":status,"q":q,"horizon":horizon,"scope":scope,"plan":plan_filter,"payment":payment,"sort":sort,"renewal_scope":renewal_scope}),
        "subscriptions_total":SalonSubscription.objects.count(),"unassigned_count":_unassigned_count(),
        "expired_count":SalonSubscription.objects.filter(status=SalonSubscription.Status.EXPIRED).count(),
        "canceled_count":SalonSubscription.objects.filter(status=SalonSubscription.Status.CANCELED).count(),
    })



def _unassigned_count():
    from apps.salons.models import Salon
    return Salon.objects.filter(platform_subscription__isnull=True).count()


@platform_required
@require_POST
def correct_subscription_status(request, subscription_id):
    """Restricted status correction, never an activation, extension or charge."""
    subscription = get_object_or_404(SalonSubscription, pk=subscription_id)
    target = request.POST.get("status", "")
    reason = request.POST.get("reason", "")
    allowed = {SalonSubscription.Status.EXPIRED, SalonSubscription.Status.CANCELED,
               SalonSubscription.Status.PAST_DUE}
    if target not in allowed:
        messages.error(request, "فعال‌سازی یا تمدید فقط پس از پیاده‌سازی تأیید پرداخت مجاز است.")
        return redirect("platform_admin:subscriptions")
    if target == SalonSubscription.Status.EXPIRED and subscription.ends_at > timezone.now():
        messages.error(request, "اشتراک هنوز از نظر تاریخ منقضی نشده است.")
        return redirect("platform_admin:subscriptions")
    try:
        _, changed = change_subscription(
            subscription_id=subscription.pk, new_status=target,
            new_ends_at=subscription.ends_at, reason=reason,
            actor=request.user, source="operator",
        )
    except ValidationError as exc:
        messages.error(request, "؛ ".join(exc.messages))
    else:
        messages.success(request, "وضعیت اشتراک ثبت شد." if changed else "تغییری لازم نبود.")
    return redirect("platform_admin:subscriptions")
