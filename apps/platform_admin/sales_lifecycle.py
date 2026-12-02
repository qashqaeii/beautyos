"""Explicit lifecycle hooks; never infer payment from manual CRM stages."""
from django.db import transaction
from apps.platform_admin.models import SalesLead, SalesActivity, PlatformSubscriptionOrder
from apps.salons.models import Salon, SalonMembership


@transaction.atomic
def capture_registration(*, salon, user):
    # Serialize per salon without imposing uniqueness on manually managed leads.
    Salon.objects.select_for_update().get(pk=salon.pk)
    existing = SalesLead.objects.filter(salon=salon).order_by("pk").first()
    if existing:
        return existing
    lead = SalesLead.objects.create(
        salon=salon, name=user.full_name or salon.name,
        phone=user.phone, source="ثبت‌نام تأییدشده", stage="new",
    )
    SalesActivity.objects.create(lead=lead, kind="note", note="ثبت‌نام حساب با شماره تأییدشده")
    return lead


@transaction.atomic
def record_verified_purchase(*, order):
    # Only called by the trusted settlement service after verified status is saved.
    if order.status != PlatformSubscriptionOrder.Status.VERIFIED or not order.verified_at:
        raise ValueError("Only verified orders can update the sales pipeline")
    Salon.objects.select_for_update().get(pk=order.salon_id)
    lead = SalesLead.objects.filter(salon_id=order.salon_id).order_by("pk").first()
    if lead is None:
        membership = SalonMembership.objects.filter(
            salon_id=order.salon_id, role=SalonMembership.Role.OWNER, is_active=True,
        ).select_related("user").order_by("pk").first()
        lead = SalesLead.objects.create(
            salon_id=order.salon_id, name=order.salon.name,
            phone=membership.user.phone if membership else "",
            source="خرید اشتراک", stage="new",
        )
    note = f"خرید اشتراک تأییدشده؛ سفارش شماره {order.pk}"
    if not lead.activities.filter(kind="note", author__isnull=True, note=note).exists():
        lead.stage = "won"
        lead.loss_reason = ""
        lead.next_followup = None
        lead.save(update_fields=["stage", "loss_reason", "next_followup", "updated_at"])
        SalesActivity.objects.create(lead=lead, kind="note", note=note)
    return lead
