from django.conf import settings
from django.db import models

from apps.core.models import SoftDeleteModel, TimeStampedModel
from apps.core.tenant import TenantModelMixin
from apps.salons.models import SalonMembership


class StaffProfile(TenantModelMixin, SoftDeleteModel, TimeStampedModel):
    membership = models.OneToOneField(
        SalonMembership,
        on_delete=models.CASCADE,
        related_name="staff_profile", null=True, blank=True,
    )
    guest = models.OneToOneField("staff.GuestProvider", on_delete=models.PROTECT, related_name="staff_profile", null=True, blank=True)
    display_name = models.CharField(max_length=120, blank=True)
    title = models.CharField(max_length=80, blank=True)
    bio = models.TextField(blank=True)
    avatar = models.ImageField(upload_to="staff/avatars/", blank=True, null=True)
    is_bookable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    calendar_color = models.CharField(
        max_length=7,
        blank=True,
        default="",
        help_text="رنگ اختصاصی نوبت‌ها در تقویم ماهانه",
    )
    services = models.ManyToManyField("services.Service", blank=True, related_name="staff_members")

    class Meta:
        indexes = [models.Index(fields=["salon", "is_active", "is_bookable"])]
        constraints = [models.CheckConstraint(condition=(models.Q(membership__isnull=False, guest__isnull=True) | models.Q(membership__isnull=True, guest__isnull=False)), name="staff_profile_exactly_one_identity")]

    def __str__(self):
        return self.full_display_name

    @property
    def user(self):
        return self.membership.user if self.membership_id else None

    @property
    def full_display_name(self) -> str:
        if self.display_name:
            return self.display_name.strip()
        if self.guest_id:
            return self.guest.name
        user = self.user
        return (getattr(user, "full_name", None) or str(user or "")).strip()

    @property
    def initials(self) -> str:
        name = self.full_display_name
        if not name:
            return "؟"
        parts = name.split()
        if len(parts) >= 2:
            return f"{parts[0][0]}{parts[-1][0]}"
        if len(name) >= 2:
            return name[:2]
        return name[0]


class StaffWorkHours(TenantModelMixin, TimeStampedModel):
    class Weekday(models.IntegerChoices):
        SAT = 0, "شنبه"
        SUN = 1, "یکشنبه"
        MON = 2, "دوشنبه"
        TUE = 3, "سه‌شنبه"
        WED = 4, "چهارشنبه"
        THU = 5, "پنجشنبه"
        FRI = 6, "جمعه"

    staff = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name="work_hours")
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_closed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["staff", "weekday"], name="unique_staff_weekday_hours"),
        ]


class StaffTimeOff(TenantModelMixin, TimeStampedModel):
    staff = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name="time_off")
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=200, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)

    @property
    def is_hourly(self):
        return self.start_time is not None and self.end_time is not None

    class Meta:
        indexes = [models.Index(fields=["staff", "start_date", "end_date"])]
        constraints = [models.CheckConstraint(condition=(models.Q(start_time__isnull=True, end_time__isnull=True) | models.Q(start_time__isnull=False, end_time__isnull=False, start_date=models.F("end_date"), end_time__gt=models.F("start_time"))), name="staff_timeoff_valid_hours")]


class SpecialistTask(TenantModelMixin, TimeStampedModel):
    staff = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name="personal_tasks")
    title = models.CharField(max_length=160)
    due_date = models.DateField(null=True, blank=True)
    completed = models.BooleanField(default=False)
    class Priority(models.TextChoices):
        LOW = "low", "پایین"
        NORMAL = "normal", "معمولی"
        HIGH = "high", "بالا"
    class Kind(models.TextChoices):
        PERSONAL = "personal", "شخصی"
        CUSTOMER = "customer", "پیگیری مشتری"
        WORK = "work", "امور کاری"
        MATERIAL = "material", "مواد مصرفی"
        OTHER = "other", "سایر"
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.PERSONAL)
    description = models.TextField(blank=True, max_length=2000)
    reminder_time = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ["completed", "due_date", "-pk"]
        indexes = [models.Index(fields=["salon", "staff", "completed"], name="staff_task_owner_idx")]


class SpecialistRequest(TenantModelMixin, TimeStampedModel):
    class Kind(models.TextChoices):
        LEAVE = "leave", "مرخصی"
        SHIFT = "shift", "تغییر شیفت"
        SETTLEMENT = "settlement", "تسویه پورسانت"
        SERVICE = "service", "افزودن تخصص"
        MATERIAL = "material", "تأمین مواد"
    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار بررسی"
        APPROVED = "approved", "تأیید شده"
        REJECTED = "rejected", "رد شده"
        WITHDRAWN = "withdrawn", "پس گرفته شده"
    staff = models.ForeignKey(StaffProfile, on_delete=models.PROTECT, related_name="specialist_requests")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    description = models.TextField(max_length=1000)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey("salons.SalonMembership", null=True, blank=True, on_delete=models.SET_NULL, related_name="reviewed_specialist_requests")

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["salon", "status", "staff"], name="staff_request_queue_idx")]


class GuestProvider(TenantModelMixin, TimeStampedModel):
    """Owner-managed collaborator, without a login or permanent membership."""
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=16, blank=True)
    specialty = models.CharField(max_length=80, blank=True)
    services = models.ManyToManyField("services.Service", blank=True, related_name="guest_providers")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "pk"]
        indexes = [models.Index(fields=["salon", "is_active"], name="staff_guest_active_idx")]


class GuestVisit(TenantModelMixin, TimeStampedModel):
    class Mode(models.TextChoices):
        PERCENT = "percent", "درصدی"
        FIXED = "fixed", "مبلغ ثابت همکاری"
        RENT = "rent", "اجاره جایگاه"

    guest = models.ForeignKey(GuestProvider, on_delete=models.PROTECT, related_name="visits")
    day = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    mode = models.CharField(max_length=10, choices=Mode.choices)
    amount = models.PositiveBigIntegerField(help_text="درصد صحیح یا مبلغ به تومان")
    cancelled = models.BooleanField(default=False)

    class Meta:
        ordering = ["-day", "start_time", "pk"]
        indexes = [models.Index(fields=["salon", "day"], name="staff_guest_visit_day_idx")]
        constraints = [
            models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="staff_guest_visit_time_order"),
            models.CheckConstraint(condition=~models.Q(mode="percent") | models.Q(amount__lte=100), name="staff_guest_visit_percent_limit"),
        ]


class GuestVisitObligation(TenantModelMixin, TimeStampedModel):
    visit = models.OneToOneField(GuestVisit, on_delete=models.PROTECT, related_name="obligation")
    kind = models.CharField(max_length=10, choices=[("fixed", "دستمزد حضور"), ("rent", "اجاره جایگاه")])
    amount_toman = models.PositiveBigIntegerField()

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="guest_obligation_positive")]


class GuestVisitPayment(TenantModelMixin, TimeStampedModel):
    obligation = models.ForeignKey(GuestVisitObligation, on_delete=models.PROTECT, related_name="payments")
    amount_toman = models.PositiveBigIntegerField()
    request_key = models.UUIDField()
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["salon", "request_key"], name="guest_payment_request_unique"),
            models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="guest_payment_positive"),
        ]


class SpecialistLocation(TimeStampedModel):
    """Private work location owned by a specialist, not a salon membership."""
    class Kind(models.TextChoices):
        FIXED = "fixed", "ثابت"
        PERIODIC = "periodic", "دوره‌ای"
        OCCASIONAL = "occasional", "موردی"
        MOBILE = "mobile", "سیار"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="specialist_locations")
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    address = models.TextField(blank=True)
    travel_minutes = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "pk"]
        indexes = [models.Index(fields=["user", "is_active"], name="staff_location_owner_idx")]

    def __str__(self):
        return self.name


class SpecialistGuestLink(TimeStampedModel):
    """Explicitly approved guest identity; never inferred from a phone number."""
    guest = models.OneToOneField(GuestProvider, on_delete=models.PROTECT, related_name="specialist_link")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="specialist_guest_links")
    specialist_accepted_at = models.DateTimeField(null=True, blank=True)
    salon_accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_confirmed(self):
        return bool(self.specialist_accepted_at and self.salon_accepted_at and not self.revoked_at)


class SpecialistBusyTime(TimeStampedModel):
    """Private global calendar block; details must never reach salon staff."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="specialist_busy_times")
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    note = models.CharField(max_length=250, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "start_at", "end_at"], name="staff_busy_user_range_idx")]
        constraints = [models.CheckConstraint(condition=models.Q(end_at__gt=models.F("start_at")), name="staff_busy_time_order")]


class SpecialistCustomer(TimeStampedModel):
    """Personal customer record; never copied from a salon automatically."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="personal_customers")
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["full_name", "pk"]
        indexes = [models.Index(fields=["user", "is_active"], name="staff_pcustomer_owner_idx")]


class SpecialistService(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="personal_services")
    name = models.CharField(max_length=120)
    duration_minutes = models.PositiveSmallIntegerField()
    price_toman = models.PositiveBigIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [models.CheckConstraint(condition=models.Q(duration_minutes__gt=0), name="staff_pservice_duration")]


class SpecialistPersonalAppointment(TimeStampedModel):
    """Personal booking backed by the shared specialist busy-time ledger."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="personal_appointments")
    customer = models.ForeignKey(SpecialistCustomer, on_delete=models.PROTECT)
    service = models.ForeignKey(SpecialistService, on_delete=models.PROTECT)
    location = models.ForeignKey(SpecialistLocation, on_delete=models.PROTECT)
    busy_time = models.OneToOneField(SpecialistBusyTime, on_delete=models.PROTECT, null=True, blank=True)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    price_toman = models.PositiveBigIntegerField()
    is_cancelled = models.BooleanField(default=False)

    class Meta:
        ordering = ["start_at", "pk"]
        constraints = [models.CheckConstraint(condition=models.Q(end_at__gt=models.F("start_at")), name="staff_personal_appt_order")]


class SpecialistPersonalPayment(TimeStampedModel):
    appointment = models.ForeignKey(SpecialistPersonalAppointment, on_delete=models.PROTECT, related_name="payments")
    amount_toman = models.PositiveBigIntegerField()
    note = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="staff_personal_payment_positive")]


class SpecialistTravelPolicy(TimeStampedModel):
    """Private minimum transition time between different workplaces."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="specialist_travel_policy",
    )
    minutes = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(minutes__lte=1440),
                name="staff_travel_minutes_limit",
            ),
        ]
