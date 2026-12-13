from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStampedModel


class SupportTicket(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "باز"
        IN_PROGRESS = "in_progress", "در حال پیگیری"
        RESOLVED = "resolved", "حل‌شده"
        CLOSED = "closed", "بسته"

    class Category(models.TextChoices):
        GENERAL = "general", "راهنمایی"
        TECHNICAL = "technical", "فنی"
        FINANCIAL = "financial", "مالی و اشتراک"
        SUGGESTION = "suggestion", "پیشنهاد"

    class Priority(models.TextChoices):
        NORMAL = "normal", "عادی"
        HIGH = "high", "بالا"
        URGENT = "urgent", "فوری"

    salon = models.ForeignKey("salons.Salon", on_delete=models.CASCADE, related_name="support_tickets")
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name="support_tickets_created",
    )
    title = models.CharField(max_length=180)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.GENERAL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    priority = models.CharField(max_length=12, choices=Priority.choices, default=Priority.NORMAL)
    last_activity_at = models.DateTimeField(default=timezone.now, db_index=True)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_platform_tickets")
    first_staff_reply_at = models.DateTimeField(null=True, blank=True)
    first_staff_reply_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    first_resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-last_activity_at", "-pk"]
        indexes = [
            models.Index(fields=["salon", "status", "-last_activity_at"], name="plat_ticket_salon_status_idx"),
            models.Index(fields=["status", "-last_activity_at"], name="plat_ticket_status_idx"),
        ]

    def __str__(self):
        return self.title


class SupportMessage(TimeStampedModel):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, related_name="support_messages",
    )
    body = models.TextField(max_length=5000)
    is_internal = models.BooleanField(default=False)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"پیام {self.pk} در درخواست {self.ticket_id}"


class SubscriptionPlan(TimeStampedModel):
    """Commercial offering of BeautyOS, unrelated to salon service prices."""

    class ProductTier(models.TextChoices):
        SALON = "salon", "سالن"
        SOLO = "solo", "متخصص مستقل"

    product_tier = models.CharField(max_length=10, choices=ProductTier.choices, default=ProductTier.SALON)
    code = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    price_toman = models.PositiveBigIntegerField(default=0)
    period_days = models.PositiveSmallIntegerField(default=30)
    trial_days = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=False, db_index=True)
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["price_toman", "pk"]
        verbose_name = "پلن اشتراک پلتفرم"
        verbose_name_plural = "پلن‌های اشتراک پلتفرم"

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.period_days < 1:
            raise ValidationError({"period_days": "دوره پلن باید حداقل یک روز باشد."})

    def __str__(self):
        return self.name


class SalonSubscription(TimeStampedModel):
    """One subscription state per salon. This model does not charge money."""

    class Status(models.TextChoices):
        TRIAL = "trial", "آزمایشی"
        ACTIVE = "active", "فعال"
        PAST_DUE = "past_due", "در انتظار پرداخت"
        EXPIRED = "expired", "منقضی"
        CANCELED = "canceled", "لغوشده"

    salon = models.OneToOneField(
        "salons.Salon", on_delete=models.CASCADE, related_name="platform_subscription",
    )
    plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.TRIAL, db_index=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    # No payment status or entitlement gate until provider-verification is implemented.

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "اشتراک سالن در BeautyOS"
        verbose_name_plural = "اشتراک سالن‌ها در BeautyOS"

    def clean(self):
        from django.core.exceptions import ValidationError
        errors = {}
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            errors["ends_at"] = "زمان پایان باید بعد از شروع اشتراک باشد."
        if self.trial_ends_at and self.starts_at and self.trial_ends_at <= self.starts_at:
            errors["trial_ends_at"] = "پایان دوره آزمایشی باید بعد از شروع باشد."
        if self.trial_ends_at and self.ends_at and self.trial_ends_at > self.ends_at:
            errors["trial_ends_at"] = "پایان دوره آزمایشی نباید پس از پایان اشتراک باشد."
        if self.status == self.Status.TRIAL and not self.trial_ends_at:
            errors["trial_ends_at"] = "برای وضعیت آزمایشی تاریخ پایان دوره لازم است."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.salon} — {self.plan}"


class PlatformActivityEvent(models.Model):
    """Privacy-minimal, immutable product-usage fact; separate from security AuditLog.

    Only an allowlisted event name and numeric count are stored. Never store customer
    names, phone numbers, appointment notes, or other salon-private payloads.
    """

    class Kind(models.TextChoices):
        APPOINTMENT_CREATED = "appointment_created", "ثبت نوبت"
        APPOINTMENT_COMPLETED = "appointment_completed", "تکمیل نوبت"
        INVOICE_CREATED = "invoice_created", "صدور فاکتور"
        CUSTOMER_CREATED = "customer_created", "ثبت مشتری"
        STAFF_CREATED = "staff_created", "افزودن متخصص"
        PUBLIC_BOOKING_ENABLED = "public_booking_enabled", "فعال‌سازی رزرو آنلاین"

    salon = models.ForeignKey(
        "salons.Salon", on_delete=models.CASCADE, related_name="platform_activity_events",
    )
    kind = models.CharField(max_length=40, choices=Kind.choices)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    count = models.PositiveIntegerField(default=1)
    # Optional idempotency key from the originating business operation.
    dedupe_key = models.CharField(max_length=120, unique=True, null=True, blank=True)

    class Meta:
        ordering = ["-occurred_at", "-pk"]
        indexes = [
            models.Index(fields=["salon", "-occurred_at"], name="plat_event_salon_date_idx"),
            models.Index(fields=["kind", "-occurred_at"], name="plat_event_kind_date_idx"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(count__gte=1), name="plat_event_count_positive"),
        ]


class SubscriptionChangeLog(models.Model):
    """Immutable record of a platform subscription state transition.

    This is not a payment receipt or evidence of a successful charge.
    """
    subscription = models.ForeignKey(
        SalonSubscription, on_delete=models.CASCADE, related_name="change_logs",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="platform_subscription_changes",
    )
    changed_at = models.DateTimeField(default=timezone.now, db_index=True)
    old_status = models.CharField(max_length=16, blank=True)
    new_status = models.CharField(max_length=16, choices=SalonSubscription.Status.choices)
    old_ends_at = models.DateTimeField(null=True, blank=True)
    new_ends_at = models.DateTimeField()
    reason = models.CharField(max_length=300)
    source = models.CharField(max_length=32, default="system")

    class Meta:
        ordering = ["-changed_at", "-pk"]
        indexes = [
            models.Index(fields=["subscription", "-changed_at"], name="plat_sub_change_date_idx"),
        ]


class PlatformSubscriptionOrder(TimeStampedModel):
    """Immutable checkout price snapshot, not a verified payment or entitlement."""
    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار پرداخت"
        VERIFIED = "verified", "تأییدشده"
        CANCELED = "canceled", "لغوشده"

    salon = models.ForeignKey(
        "salons.Salon", on_delete=models.PROTECT, related_name="platform_orders",
    )
    plan = models.ForeignKey(
        SubscriptionPlan, on_delete=models.PROTECT, related_name="platform_orders",
    )
    request_key = models.UUIDField(unique=True)
    amount_toman = models.PositiveBigIntegerField()
    period_days = models.PositiveSmallIntegerField()
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True,
    )
    # Only a trusted gateway verification service may eventually set VERIFIED.
    provider = models.CharField(max_length=40, blank=True)
    provider_reference = models.CharField(max_length=120, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "provider_reference"],
                condition=models.Q(status="verified"),
                name="plat_order_verified_ref_unique",
            ),
        ]


class SalesLead(TimeStampedModel):
    name = models.CharField(max_length=180)
    phone = models.CharField(max_length=32, blank=True, db_index=True)
    source = models.CharField(max_length=120, blank=True)
    stage = models.CharField(max_length=20, choices=[("new", "سرنخ جدید"), ("contacted", "تماس اولیه"), ("demo", "معرفی محصول"), ("trial", "آزمایشی"), ("won", "خرید موفق"), ("lost", "عدم خرید")], default="new", db_index=True)
    score = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])
    next_followup = models.DateTimeField(null=True, blank=True, db_index=True)
    loss_reason = models.CharField(max_length=250, blank=True)
    salon = models.ForeignKey("salons.Salon", null=True, blank=True, on_delete=models.SET_NULL, related_name="sales_leads")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="platform_sales_leads")

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.name


class SalesActivity(TimeStampedModel):
    lead = models.ForeignKey(SalesLead, on_delete=models.CASCADE, related_name="activities")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    kind = models.CharField(max_length=20, choices=[("call", "تماس"), ("meeting", "جلسه"), ("note", "یادداشت")])
    note = models.TextField(max_length=4000)

    class Meta:
        ordering = ["-created_at", "-pk"]


class CustomerSuccessTask(TimeStampedModel):
    class Kind(models.TextChoices):
        ONBOARDING = "onboarding", "راه‌اندازی"
        RECOVERY = "recovery", "بازیابی فعالیت"
        RENEWAL = "renewal", "تمدید اشتراک"
        SUPPORT = "support", "پیگیری پشتیبانی"
        OTHER = "other", "سایر"

    salon = models.ForeignKey("salons.Salon", on_delete=models.CASCADE, related_name="success_tasks")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    note = models.TextField(max_length=2000)
    due_at = models.DateTimeField(db_index=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="success_tasks")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="created_success_tasks")
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="completed_success_tasks")
    outcome = models.TextField(max_length=2000, blank=True)

    class Meta:
        ordering = ["due_at", "pk"]


class CustomerFeedback(TimeStampedModel):
    class Kind(models.TextChoices):
        CSAT = "csat", "رضایت مشتری"
        NPS = "nps", "وفاداری مشتری"
        FEATURE = "feature", "درخواست امکانات"
        INTERVIEW = "interview", "مصاحبه مشتری"
        COMPLAINT = "complaint", "شکایت"

    class Status(models.TextChoices):
        NEW = "new", "جدید"
        REVIEW = "review", "در حال بررسی"
        CLOSED = "closed", "بسته"

    salon = models.ForeignKey("salons.Salon", on_delete=models.CASCADE, related_name="platform_feedback")
    kind = models.CharField(max_length=20, choices=Kind.choices, db_index=True)
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    comment = models.TextField(max_length=3000, blank=True)
    source = models.CharField(max_length=120)
    received_at = models.DateTimeField(db_index=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW, db_index=True)

    class Meta:
        ordering = ["-received_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=(
                models.Q(kind="csat", score__isnull=False, score__gte=1, score__lte=5)
                | models.Q(kind="nps", score__isnull=False, score__gte=0, score__lte=10)
                | models.Q(kind__in=["feature", "interview", "complaint"], score__isnull=True)
            ), name="plat_feedback_valid_score"),
        ]


class PlatformExpense(TimeStampedModel):
    """Recorded cash outflow of BeautyOS, independent of tenant expenses."""
    category = models.CharField(max_length=20, choices=[["hosting","زیرساخت و سرور"],["marketing","بازاریابی"],["staff","حقوق و تیم"],["software","نرم‌افزار"],["tax","مالیات و عوارض"],["other","سایر"]], db_index=True)
    title = models.CharField(max_length=180)
    amount_toman = models.PositiveBigIntegerField()
    paid_on = models.DateField(db_index=True)
    recurring = models.BooleanField(default=False)
    reference = models.CharField(max_length=120, blank=True)
    note = models.TextField(max_length=2000, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="recorded_platform_expenses")
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="voided_platform_expenses")
    void_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-paid_on", "-pk"]
        constraints = [models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="plat_expense_positive")]


class PlatformRefund(TimeStampedModel):
    """Manual record of an externally completed refund; never initiates payment."""
    order = models.ForeignKey(PlatformSubscriptionOrder, on_delete=models.PROTECT, related_name="refunds")
    amount_toman = models.PositiveBigIntegerField()
    refunded_on = models.DateField(db_index=True)
    reference = models.CharField(max_length=120, unique=True)
    reason = models.CharField(max_length=300)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-refunded_on", "-pk"]
        constraints = [models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="plat_refund_positive")]


class PlatformMonthlyBudget(TimeStampedModel):
    jalali_year = models.PositiveSmallIntegerField()
    jalali_month = models.PositiveSmallIntegerField()
    receipts_target = models.PositiveBigIntegerField()
    expense_limit = models.PositiveBigIntegerField()
    marketing_limit = models.PositiveBigIntegerField()
    note = models.CharField(max_length=300, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-jalali_year", "-jalali_month"]
        constraints = [
            models.UniqueConstraint(fields=["jalali_year", "jalali_month"], name="plat_budget_unique_month"),
            models.CheckConstraint(condition=models.Q(jalali_month__gte=1, jalali_month__lte=12, jalali_year__gte=1200, jalali_year__lte=1600), name="plat_budget_valid_month"),
            models.CheckConstraint(condition=models.Q(marketing_limit__lte=models.F("expense_limit")), name="plat_budget_marketing_limit"),
        ]


class PlatformExpenseSchedule(TimeStampedModel):
    title = models.CharField(max_length=180)
    category = models.CharField(max_length=20, choices=PlatformExpense._meta.get_field("category").choices)
    expected_toman = models.PositiveBigIntegerField()
    interval_months = models.PositiveSmallIntegerField(default=1)
    anchor_day = models.PositiveSmallIntegerField()
    next_due = models.DateField(db_index=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["next_due", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(expected_toman__gt=0), name="plat_schedule_positive"),
            models.CheckConstraint(condition=models.Q(interval_months__gte=1, interval_months__lte=12, anchor_day__gte=1, anchor_day__lte=31), name="plat_schedule_interval"),
        ]


class PlatformScheduledPayment(TimeStampedModel):
    schedule = models.ForeignKey(PlatformExpenseSchedule, on_delete=models.PROTECT, related_name="payments")
    due_on = models.DateField()
    expense = models.OneToOneField(PlatformExpense, on_delete=models.PROTECT, related_name="scheduled_payment")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["schedule", "due_on"], name="plat_schedule_unique_due")]


class MarketingCampaign(TimeStampedModel):
    name = models.CharField(max_length=180)
    code = models.SlugField(max_length=80, unique=True)
    channel = models.CharField(max_length=80)
    channel_ref = models.ForeignKey("MarketingChannel", null=True, blank=True, on_delete=models.PROTECT, related_name="campaigns")
    objective = models.TextField(max_length=1000)
    starts_on = models.DateField()
    ends_on = models.DateField()
    budget_toman = models.PositiveBigIntegerField(default=0)
    target_leads = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=[("draft", "پیش‌نویس"), ("active", "در حال اجرا"), ("paused", "متوقف"), ("completed", "تکمیل‌شده")], default="draft", db_index=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-starts_on", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="plat_campaign_dates"),
        ]

    def __str__(self):
        return self.name


class MarketingChannel(TimeStampedModel):
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=80, unique=True)
    kind = models.CharField(max_length=16, choices=[("paid", "پرداختی"), ("organic", "ارگانیک"), ("partner", "همکاری"), ("other", "سایر")])
    is_active = models.BooleanField(default=True)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class RegistrationAttribution(TimeStampedModel):
    """One first-touch campaign label per verified new salon; not causal attribution."""
    salon = models.OneToOneField("salons.Salon", on_delete=models.CASCADE, related_name="registration_attribution")
    campaign = models.ForeignKey(MarketingCampaign, on_delete=models.PROTECT, related_name="registrations")
    channel = models.ForeignKey(MarketingChannel, on_delete=models.PROTECT, related_name="registrations")
    touched_at = models.DateTimeField(db_index=True)
    source = models.CharField(max_length=80)
    medium = models.CharField(max_length=100, blank=True)
    campaign_code = models.CharField(max_length=80)

    class Meta:
        ordering = ["-created_at", "-pk"]


class CampaignExpenseLink(TimeStampedModel):
    expense = models.OneToOneField(PlatformExpense, on_delete=models.PROTECT, related_name="campaign_link")
    campaign = models.ForeignKey(MarketingCampaign, on_delete=models.PROTECT, related_name="expense_links")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)


class SubscriptionCoupon(TimeStampedModel):
    code = models.SlugField(max_length=60, unique=True)
    kind = models.CharField(max_length=10, choices=[("percent", "درصدی"), ("fixed", "مبلغ ثابت")])
    value = models.PositiveBigIntegerField()
    starts_on = models.DateField()
    ends_on = models.DateField()
    max_uses = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)
    plan = models.ForeignKey(SubscriptionPlan, null=True, blank=True, on_delete=models.PROTECT)
    campaign = models.ForeignKey(MarketingCampaign, null=True, blank=True, on_delete=models.PROTECT)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on"), max_uses__gte=1, value__gte=1), name="plat_coupon_valid"),
            models.CheckConstraint(condition=models.Q(kind="fixed") | models.Q(kind="percent", value__lte=99), name="plat_coupon_kind_value"),
        ]

    def __str__(self):
        return self.code


class CouponRedemption(TimeStampedModel):
    coupon = models.ForeignKey(SubscriptionCoupon, on_delete=models.PROTECT, related_name="redemptions")
    order = models.OneToOneField(PlatformSubscriptionOrder, on_delete=models.PROTECT, related_name="coupon_redemption")
    original_toman = models.PositiveBigIntegerField()
    discount_toman = models.PositiveBigIntegerField()

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(discount_toman__gt=0, original_toman__gt=models.F("discount_toman")), name="plat_coupon_discount_valid")]


class ReferralCode(TimeStampedModel):
    salon = models.OneToOneField("salons.Salon", on_delete=models.PROTECT, related_name="platform_referral_code")
    code = models.SlugField(max_length=40, unique=True)
    reward_toman = models.PositiveBigIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class ReferralRegistration(TimeStampedModel):
    code = models.ForeignKey(ReferralCode, on_delete=models.PROTECT, related_name="registrations")
    salon = models.OneToOneField("salons.Salon", on_delete=models.PROTECT, related_name="platform_referral_registration")
    touched_at = models.DateTimeField()
    reward_toman = models.PositiveBigIntegerField(default=0)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    decision = models.CharField(max_length=10, choices=[("pending", "در انتظار"), ("approved", "تأیید"), ("rejected", "رد")], default="pending")
    review_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class GrowthExperiment(TimeStampedModel):
    impact = models.PositiveSmallIntegerField(default=5)
    confidence = models.PositiveSmallIntegerField(default=5)
    ease = models.PositiveSmallIntegerField(default=5)
    learnings = models.TextField(max_length=2000, blank=True)
    decision = models.CharField(max_length=500, blank=True)
    name = models.CharField(max_length=160)
    hypothesis = models.TextField(max_length=1500)
    metric = models.CharField(max_length=160)
    control_label = models.CharField(max_length=120)
    variant_label = models.CharField(max_length=120)
    starts_on = models.DateField()
    ends_on = models.DateField()
    min_per_arm = models.PositiveIntegerField(default=100)
    status = models.CharField(max_length=12, choices=[("draft", "پیش‌نویس"), ("running", "در حال اجرا"), ("closed", "پایان‌یافته")], default="draft")
    control_n = models.PositiveIntegerField(default=0)
    control_success = models.PositiveIntegerField(default=0)
    variant_n = models.PositiveIntegerField(default=0)
    variant_success = models.PositiveIntegerField(default=0)
    evidence = models.TextField(max_length=2000, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on"), min_per_arm__gte=1), name="growth_exp_dates_sample"),
            models.CheckConstraint(condition=models.Q(control_success__lte=models.F("control_n"), variant_success__lte=models.F("variant_n")), name="growth_exp_valid_counts"),
        ]


class PlatformWorkflow(TimeStampedModel):
    name = models.CharField(max_length=160)
    trigger = models.CharField(max_length=20, choices=[("onboarding", "راه‌اندازی ناتمام"), ("renewal", "نزدیک انقضا"), ("recovery", "افت فعالیت")])
    note = models.CharField(max_length=500)
    is_active = models.BooleanField(default=False)
    audience = models.CharField(max_length=12, choices=[("all", "همه"), ("paid", "خریداران"), ("unpaid", "بدون خرید تأییدشده")], default="all")
    due_days = models.PositiveSmallIntegerField(default=1)
    cooldown_days = models.PositiveSmallIntegerField(default=30)
    batch_limit = models.PositiveSmallIntegerField(default=100)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.CheckConstraint(condition=models.Q(due_days__lte=30, cooldown_days__gte=1, cooldown_days__lte=365, batch_limit__gte=1, batch_limit__lte=100), name="plat_workflow_bounds")]


class PlatformWorkflowExecution(TimeStampedModel):
    workflow = models.ForeignKey(PlatformWorkflow, on_delete=models.PROTECT, related_name="executions")
    salon = models.ForeignKey("salons.Salon", on_delete=models.CASCADE)
    period_key = models.CharField(max_length=16)
    task = models.OneToOneField(CustomerSuccessTask, on_delete=models.PROTECT)
    
    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["workflow", "salon", "period_key"], name="plat_workflow_period_unique")]


class PlatformContactPreference(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="platform_contact_preferences")
    channel = models.CharField(max_length=8, choices=[("sms", "پیامک"), ("email", "ایمیل")])
    destination = models.CharField(max_length=254)
    opted_in = models.BooleanField(default=False)
    evidence = models.CharField(max_length=500)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "channel"], name="plat_contact_channel_unique")]


class PlatformMessageTemplate(TimeStampedModel):
    title = models.CharField(max_length=120)
    channel = models.CharField(max_length=8, choices=[("sms", "پیامک"), ("email", "ایمیل")])
    subject = models.CharField(max_length=160, blank=True)
    body = models.TextField(max_length=2000)
    class Meta:
        ordering = ["-created_at", "-pk"]
    def __str__(self):
        return self.title


class PlatformMessage(TimeStampedModel):
    preference = models.ForeignKey(PlatformContactPreference, on_delete=models.CASCADE)
    template = models.ForeignKey(PlatformMessageTemplate, on_delete=models.PROTECT)
    destination = models.CharField(max_length=254)
    subject = models.CharField(max_length=160, blank=True)
    body = models.TextField(max_length=2000)
    scheduled_at = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=12, choices=[("queued", "در صف"), ("canceled", "لغوشده"), ("blocked", "مسدود")], default="queued", db_index=True)
    reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["preference", "template", "scheduled_at"], name="plat_message_unique_slot")]


class SEOKeyword(TimeStampedModel):
    phrase = models.CharField(max_length=160, unique=True)
    cluster = models.CharField(max_length=100, blank=True)
    intent = models.CharField(max_length=16, choices=[("info", "اطلاعاتی"), ("commercial", "بررسی خرید"), ("transaction", "خرید"), ("navigation", "ناوبری")], default="info")
    priority = models.PositiveSmallIntegerField(default=3)
    status = models.CharField(max_length=16, choices=[("idea", "فرصت"), ("planned", "برنامه‌ریزی‌شده"), ("covered", "پوشش داده‌شده")], default="idea")
    article = models.ForeignKey("website.BlogPost", null=True, blank=True, on_delete=models.SET_NULL)
    note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-priority", "phrase", "pk"]
        constraints = [models.CheckConstraint(condition=models.Q(priority__gte=1, priority__lte=5), name="plat_seo_keyword_priority")]

    def __str__(self):
        return self.phrase


class EditorialPlan(TimeStampedModel):
    title = models.CharField(max_length=200)
    keyword = models.ForeignKey(SEOKeyword, null=True, blank=True, on_delete=models.SET_NULL)
    article = models.OneToOneField("website.BlogPost", null=True, blank=True, on_delete=models.SET_NULL)
    scheduled_on = models.DateField(db_index=True)
    status = models.CharField(max_length=16, choices=[("idea", "ایده"), ("writing", "در حال نگارش"), ("review", "بازبینی"), ("ready", "آماده انتشار")], default="idea")
    brief = models.TextField(max_length=3000, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    class Meta:
        ordering = ["scheduled_on", "pk"]


class ContentLanding(TimeStampedModel):
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=120, unique=True, allow_unicode=True)
    description = models.CharField(max_length=320)
    body = models.TextField(max_length=15000)
    is_published = models.BooleanField(default=False)
    campaign = models.ForeignKey(MarketingCampaign, null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return self.title


class SEOCompetitor(TimeStampedModel):
    name = models.CharField(max_length=120)
    url = models.URLField(max_length=500)
    observed_on = models.DateField()
    evidence = models.TextField(max_length=2000)
    strengths = models.TextField(max_length=2000, blank=True)
    gaps = models.TextField(max_length=2000, blank=True)
    class Meta:
        ordering = ["-observed_on", "-pk"]


class SEOReportRow(TimeStampedModel):
    source = models.CharField(max_length=8, choices=[("gsc","سرچ کنسول"),("ga4","آنالیتیکس")])
    property_key = models.CharField(max_length=200)
    day = models.DateField()
    path = models.CharField(max_length=500)
    visits = models.PositiveBigIntegerField()
    impressions = models.PositiveBigIntegerField(null=True, blank=True)
    position = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    conversions = models.PositiveBigIntegerField(null=True, blank=True)
    evidence = models.CharField(max_length=300)
    class Meta:
        ordering = ["-day","path","pk"]
        constraints = [models.UniqueConstraint(fields=["source","property_key","day","path"],name="plat_seo_report_unique")]


class SocialAccount(TimeStampedModel):
    network = models.CharField(max_length=16, choices=[("instagram","اینستاگرام"),("telegram","تلگرام")])
    handle = models.CharField(max_length=100)
    profile_url = models.URLField(max_length=500, blank=True)
    is_active = models.BooleanField(default=True)
    class Meta:
        ordering = ["network","handle","pk"]
        constraints = [models.UniqueConstraint(fields=["network","handle"],name="plat_social_account_unique")]
    def __str__(self):
        return f"{self.get_network_display()} · {self.handle}"


class SocialIdea(TimeStampedModel):
    title = models.CharField(max_length=200)
    pillar = models.CharField(max_length=100, blank=True)
    brief = models.TextField(max_length=3000)
    status = models.CharField(max_length=12, choices=[("idea","ایده"),("planned","برنامه‌ریزی"),("used","استفاده‌شده")],default="idea")
    class Meta:
        ordering = ["-created_at","-pk"]
    def __str__(self):
        return self.title


class SocialPostPlan(TimeStampedModel):
    account = models.ForeignKey(SocialAccount,on_delete=models.PROTECT)
    idea = models.ForeignKey(SocialIdea,null=True,blank=True,on_delete=models.SET_NULL)
    campaign = models.ForeignKey(MarketingCampaign,null=True,blank=True,on_delete=models.SET_NULL)
    title = models.CharField(max_length=200)
    caption = models.TextField(max_length=4000,blank=True)
    format = models.CharField(max_length=16,choices=[("post","پست"),("reel","ریلز"),("story","استوری"),("message","پیام کانال")])
    scheduled_on = models.DateField(db_index=True)
    status = models.CharField(max_length=16,choices=[("draft","پیش‌نویس"),("ready","آماده"),("published","منتشرشده دستی"),("canceled","لغوشده")],default="draft")
    published_url = models.URLField(max_length=500,blank=True)
    published_at = models.DateTimeField(null=True,blank=True)
    class Meta:
        ordering = ["scheduled_on","pk"]
    def __str__(self):
        return self.title


class SocialSnapshot(TimeStampedModel):
    post = models.ForeignKey(SocialPostPlan,on_delete=models.PROTECT)
    day = models.DateField()
    impressions = models.PositiveBigIntegerField(null=True,blank=True)
    reach = models.PositiveBigIntegerField(null=True,blank=True)
    interactions = models.PositiveBigIntegerField(null=True,blank=True)
    clicks = models.PositiveBigIntegerField(null=True,blank=True)
    evidence = models.CharField(max_length=500)
    class Meta:
        ordering = ["-day","-pk"]
        constraints = [models.UniqueConstraint(fields=["post","day"],name="plat_social_snapshot_unique")]


class SocialPartner(TimeStampedModel):
    name = models.CharField(max_length=160)
    profile_url = models.URLField(max_length=500)
    campaign = models.ForeignKey(MarketingCampaign,null=True,blank=True,on_delete=models.SET_NULL)
    status = models.CharField(max_length=16,choices=[("prospect","پیشنهاد"),("negotiation","مذاکره"),("agreed","توافق"),("completed","پایان"),("canceled","لغو")],default="prospect")
    proposed_cost = models.PositiveBigIntegerField(null=True,blank=True)
    note = models.TextField(max_length=2000,blank=True)
    class Meta:
        ordering = ["-updated_at","-pk"]


class ProductRoadmapItem(TimeStampedModel):
    title = models.CharField(max_length=200)
    problem = models.TextField(max_length=3000)
    evidence = models.TextField(max_length=2000)
    reach = models.PositiveIntegerField()
    impact = models.PositiveSmallIntegerField(choices=[(1,"کم"),(2,"متوسط"),(3,"زیاد")])
    confidence = models.PositiveSmallIntegerField()
    effort = models.PositiveIntegerField()
    status = models.CharField(max_length=16,choices=[("idea","پیشنهاد"),("planned","برنامه‌ریزی"),("doing","در حال اجرا"),("done","انجام‌شده"),("rejected","ردشده")],default="idea")
    target_on = models.DateField(null=True,blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    class Meta:
        ordering = ["-created_at","-pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(impact__gte=1,impact__lte=3,confidence__lte=100,effort__gte=1),name="plat_roadmap_valid_inputs"),
        ]


class SupportKnowledge(TimeStampedModel):
    title = models.CharField(max_length=180)
    kind = models.CharField(max_length=12, choices=[("guide","راهنما"),("faq","سؤال متداول")], default="guide")
    body = models.TextField(max_length=10000)
    is_active = models.BooleanField(default=False)
    class Meta:
        ordering = ["-updated_at","-pk"]


class OperationsRecord(TimeStampedModel):
    kind = models.CharField(max_length=16,choices=[("incident","رخداد"),("release","انتشار"),("backup","پشتیبان‌گیری"),("restore","آزمون بازیابی"),("privacy","حریم خصوصی"),("config","درخواست تغییر تنظیمات"),("security","بازبینی امنیت"),("health","بررسی سلامت")])
    title = models.CharField(max_length=180)
    severity = models.CharField(max_length=12,choices=[("normal","عادی"),("high","بالا"),("critical","بحرانی")],default="normal")
    evidence = models.TextField(max_length=2000)
    status = models.CharField(max_length=12,choices=[("open","باز"),("closed","بسته")],default="open")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL,related_name="+")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="+")
    closed_at = models.DateTimeField(null=True,blank=True)
    resolution = models.TextField(max_length=2000,blank=True)
    class Meta:
        ordering = ["-created_at","-pk"]


class TrackingLink(TimeStampedModel):
    title = models.CharField(max_length=150)
    url = models.TextField()
    fingerprint = models.CharField(max_length=64, unique=True)
    source = models.CharField(max_length=80)
    medium = models.CharField(max_length=100)
    campaign_code = models.CharField(max_length=80)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    class Meta:
        ordering = ["-created_at", "-pk"]


class SavedAudience(TimeStampedModel):
    """Saved allowlisted audience filters; membership is evaluated at read time."""
    name = models.CharField(max_length=120)
    criteria = models.JSONField(default=dict)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.SET_NULL,null=True,related_name="saved_platform_audiences")


class TechnicalSEOScan(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    origin = models.URLField(max_length=500)
    results = models.JSONField(default=list)
    coverage = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at", "-pk"]


class SEOSearchQuery(models.Model):
    property_key = models.CharField(max_length=200)
    day = models.DateField()
    phrase = models.CharField(max_length=500)
    clicks = models.PositiveBigIntegerField()
    impressions = models.PositiveBigIntegerField()
    position = models.DecimalField(max_digits=10, decimal_places=3, null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["property_key", "day", "phrase"], name="plat_seo_query_unique")]


class SubscriptionUpgradeDraft(TimeStampedModel):
    """Non-payable, immutable-by-service pricing snapshot; never a payment order."""
    subscription = models.ForeignKey(SalonSubscription, on_delete=models.PROTECT, related_name="upgrade_drafts")
    source_plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name="+")
    target_plan = models.ForeignKey(SubscriptionPlan, on_delete=models.PROTECT, related_name="+")
    request_key = models.UUIDField(unique=True)
    source_updated_at = models.DateTimeField()
    source_ends_at = models.DateTimeField()
    target_period_days = models.PositiveSmallIntegerField()
    list_price_toman = models.PositiveBigIntegerField()
    credit_toman = models.PositiveBigIntegerField()
    applied_credit_toman = models.PositiveBigIntegerField()
    payable_toman = models.PositiveBigIntegerField()
    expires_at = models.DateTimeField()
    canceled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~models.Q(source_plan=models.F("target_plan")), name="upgrade_different_plans"),
            models.CheckConstraint(condition=models.Q(target_period_days__gt=0, list_price_toman__gt=0), name="upgrade_positive_period_price"),
            models.CheckConstraint(condition=models.Q(credit_toman__gte=models.F("applied_credit_toman")), name="upgrade_credit_cap"),
            models.CheckConstraint(condition=models.Q(list_price_toman=models.F("applied_credit_toman")+models.F("payable_toman")), name="upgrade_price_balance"),
        ]


class SubscriptionPaidPeriod(TimeStampedModel):
    """Auditable allocation of a verified purchase; not a spendable wallet."""
    subscription = models.ForeignKey(SalonSubscription, on_delete=models.PROTECT, related_name="paid_periods")
    order = models.OneToOneField(PlatformSubscriptionOrder, on_delete=models.PROTECT, related_name="paid_period")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    paid_toman = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="paid_period_positive_duration"),
        ]
        indexes = [models.Index(fields=["subscription", "starts_at"], name="paid_period_sub_start_idx")]
