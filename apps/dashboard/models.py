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
    appointment_id_ref = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["salon", "status", "follow_up_on"], name="dash_lead_due_idx")]
