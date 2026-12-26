from django.conf import settings
from django.db import models
from apps.core.models import TimeStampedModel
from apps.core.tenant import TenantModelMixin


class ReceptionLead(TenantModelMixin, TimeStampedModel):
    class Source(models.TextChoices):
        PHONE = "phone", "تلفن"
        INSTAGRAM = "instagram", "اینستاگرام"
        WHATSAPP = "whatsapp", "واتساپ"
        WEBSITE = "website", "وب‌سایت"
        REFERRAL = "referral", "معرفی"
        WALK_IN = "walk_in", "حضوری"

    class Status(models.TextChoices):
        NEW = "new", "درخواست جدید"
        CONSULTED = "consulted", "مشاوره انجام شد"
        QUOTED = "quoted", "قیمت اعلام شد"
        BOOKED = "booked", "رزرو شد"
        CLOSED = "closed", "مختومه"

    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=16, blank=True)
    contact_handle = models.CharField(max_length=120, blank=True)
    source = models.CharField(max_length=16, choices=Source.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    requested_service = models.CharField(max_length=120)
    notes = models.TextField(blank=True, max_length=1000)
    follow_up_on = models.DateField(null=True, blank=True)
    follow_up_time = models.TimeField(null=True, blank=True)
    appointment_id_ref = models.PositiveBigIntegerField(null=True, blank=True)
    event_date = models.DateField(null=True, blank=True)
    budget_toman = models.PositiveBigIntegerField(null=True, blank=True)
    quoted_price_toman = models.PositiveBigIntegerField(null=True, blank=True)
    close_reason = models.CharField(max_length=500, blank=True, default="")
    followup_history = models.JSONField(default=list, blank=True)
    responsible_member = models.ForeignKey("salons.SalonMembership", null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_reception_leads")

    class Meta:
        indexes = [models.Index(fields=["salon", "status", "follow_up_on"], name="dash_lead_due_idx")]


class ReceptionDayChecklist(TenantModelMixin, TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    day = models.DateField()
    checked = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["salon", "user", "day"], name="dash_checklist_user_day")]


class ReceptionHandover(TenantModelMixin, TimeStampedModel):
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sent_reception_handovers")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="received_reception_handovers")
    day = models.DateField()
    handover_time = models.TimeField(null=True, blank=True)
    note = models.TextField(max_length=2000)
    checklist_snapshot = models.JSONField(default=list, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["salon", "recipient", "received_at"], name="dash_handover_inbox_idx")]


class ReceptionTask(TenantModelMixin, TimeStampedModel):
    class Priority(models.IntegerChoices):
        NORMAL = 1, "عادی"
        IMPORTANT = 2, "مهم"
        URGENT = 3, "فوری"

    creator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_reception_tasks")
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assigned_reception_tasks")
    title = models.CharField(max_length=160)
    due_on = models.DateField()
    due_time = models.TimeField(null=True, blank=True)
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.NORMAL)
    description = models.TextField(blank=True, default="", max_length=1000)

    @staticmethod
    def due_filter(now=None):
        from django.utils import timezone
        local = timezone.localtime(now or timezone.now())
        return models.Q(completed_at__isnull=True) & (
            models.Q(due_on__lt=local.date()) |
            (models.Q(due_on=local.date()) & (
                models.Q(due_time__isnull=True) | models.Q(due_time__lte=local.time())
            ))
        )

    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["salon", "assignee", "due_on"], name="dash_task_due_idx")]



class BridalPackage(TenantModelMixin, TimeStampedModel):
    """A service bundle offer, not a prepaid session sale."""
    class Tier(models.TextChoices):
        ECONOMY = "economy", "اقتصادی"
        STANDARD = "standard", "ساده"
        VIP = "vip", "VIP"

    tier = models.CharField(max_length=12, choices=Tier.choices, default=Tier.STANDARD)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, max_length=2000)
    price_toman = models.PositiveBigIntegerField()
    services = models.ManyToManyField("services.Service", related_name="bridal_packages")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [models.UniqueConstraint(fields=["salon", "name"], name="unique_bridal_package_name")]

    def __str__(self):
        return self.name


class BridalCase(TenantModelMixin, TimeStampedModel):
    class Status(models.TextChoices):
        CONSULTATION = "consultation", "مشاوره"
        AGREED = "agreed", "توافق اولیه"
        PREPARING = "preparing", "در حال آماده‌سازی"
        COMPLETED = "completed", "تکمیل شده"
        CANCELLED = "cancelled", "لغو شده"

    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="bridal_cases")
    lead = models.OneToOneField("dashboard.ReceptionLead", null=True, blank=True, on_delete=models.PROTECT, related_name="bridal_case")
    package = models.ForeignKey(BridalPackage, on_delete=models.PROTECT, related_name="cases")
    package_snapshot = models.JSONField(default=dict, blank=True)
    event_date = models.DateField()
    ready_time = models.TimeField(null=True, blank=True)
    agreed_price_toman = models.PositiveBigIntegerField()
    planned_deposit_toman = models.PositiveBigIntegerField(default=0)
    deposit_due_on = models.DateField(null=True, blank=True)
    contract_reference = models.CharField(max_length=80, blank=True, default="")
    contract_signed_on = models.DateField(null=True, blank=True)
    consultation_date = models.DateField(null=True, blank=True)
    follow_up_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONSULTATION)
    notes = models.TextField(blank=True, max_length=3000)

    @property
    def remaining_toman(self):
        return max(self.agreed_price_toman - self.received_toman, 0)

    @property
    def received_toman(self):
        gross = getattr(self, "received_gross_toman", 0) or 0
        refunds = getattr(self, "refunded_toman", 0) or 0
        return max(int(gross) - int(refunds), 0)

    class Meta:
        ordering = ["event_date", "pk"]


class BridalReceiptRequest(TenantModelMixin, TimeStampedModel):
    """Idempotency record for an actual bridal receipt in the existing finance ledger."""
    request_key = models.UUIDField()
    case = models.ForeignKey("dashboard.BridalCase", on_delete=models.PROTECT, related_name="receipt_requests")
    payment = models.OneToOneField("finance.Payment", on_delete=models.PROTECT, related_name="bridal_receipt_request")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["salon", "request_key"], name="dash_bridal_receipt_request_key")]


class BridalServicePlan(TenantModelMixin, TimeStampedModel):
    """Draft service schedule; not an appointment until booked in the calendar."""
    case = models.ForeignKey("dashboard.BridalCase", on_delete=models.PROTECT, related_name="service_plans")
    service = models.ForeignKey("services.Service", on_delete=models.PROTECT)
    staff = models.ForeignKey("staff.StaffProfile", on_delete=models.PROTECT)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    notes = models.CharField(max_length=500, blank=True)
    appointment = models.OneToOneField("appointments.Appointment", null=True, blank=True, on_delete=models.PROTECT, related_name="bridal_service_plan")

    class Meta:
        ordering = ["start_at", "pk"]
        indexes = [models.Index(fields=["salon", "staff", "start_at"], name="bridal_staff_slot_idx")]
