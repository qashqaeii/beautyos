from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, OTPChallenge
from apps.accounts.services.otp import OTPInvalid, _hash_code, verify_otp
from apps.inventory.models import InventoryItem, StockMovement
from apps.inventory.services import apply_movement, audit_inventory_consistency
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonMembership


@pytest.mark.django_db
def test_solo_stale_team_membership_cannot_access_workspace(client, salon, owner_membership):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-security", name="Solo", product_tier="solo")
    SalonSubscription.objects.update_or_create(salon=salon, defaults={
        "plan":plan,"status":"active","starts_at":now-timedelta(days=1),"ends_at":now+timedelta(days=30)})
    user = User.objects.create_user(phone="+989121115537", full_name="منشی قبلی")
    member = SalonMembership.objects.create(salon=salon, user=user, role=SalonMembership.Role.RECEPTIONIST)
    client.force_login(user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session["explicit_salon_id"] = str(salon.pk)
    session.save()
    assert client.get(reverse("inventory:list")).status_code == 403
    assert client.get(reverse("finance:overview")).status_code == 403
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    assert client.post(reverse("salons_members:toggle_staff_manage", args=[member.pk])).status_code == 403
    assert client.post(reverse("salons_members:invite"), {"phone":"+989121115538","role":"specialist"}).status_code == 403
    member.refresh_from_db()
    assert not member.can_manage_staff


@pytest.mark.django_db
def test_otp_wrong_session_does_not_consume_or_increment():
    phone = "+989121115539"
    row = OTPChallenge.objects.create(phone=phone, purpose=OTPChallenge.Purpose.BOOKING_VERIFY,
        code_hash=_hash_code("123456",phone), expires_at=timezone.now()+timedelta(minutes=5))
    with pytest.raises(OTPInvalid):
        verify_otp(phone=phone,purpose=row.purpose,code="123456",challenge_id=row.pk+1)
    row.refresh_from_db()
    assert row.consumed_at is None and row.attempts == 0
    assert verify_otp(phone=phone,purpose=row.purpose,code="123456",challenge_id=row.pk).pk == row.pk
    with pytest.raises(OTPInvalid):
        verify_otp(phone=phone,purpose=row.purpose,code="123456",challenge_id=row.pk)


@pytest.mark.django_db
def test_inventory_adjustment_and_invalid_quantities(salon, salon_b):
    item = InventoryItem.objects.create(salon=salon,name="مواد",quantity=0)
    for kind, quantity in ((StockMovement.Kind.IN,10),(StockMovement.Kind.ADJUST,6),(StockMovement.Kind.OUT,2)):
        apply_movement(salon=salon,item=item,kind=kind,quantity=Decimal(quantity))
    item.refresh_from_db()
    assert item.quantity == 4
    assert audit_inventory_consistency(salon=salon)["quantity_drift"] == []
    for amount in ("NaN","Infinity","0.001","-1","10000000000"):
        with pytest.raises(ValidationError):
            apply_movement(salon=salon,item=item,kind=StockMovement.Kind.IN,quantity=amount)
    with pytest.raises(ValidationError):
        apply_movement(salon=salon_b,item=item,kind=StockMovement.Kind.IN,quantity=1)
    item.refresh_from_db()
    assert item.quantity == 4
    assert StockMovement.scoped(salon).count() == 3
