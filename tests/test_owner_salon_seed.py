import pytest
from django.db import connection
from django.core.management import call_command
from django.core.management.base import CommandError
from apps.accounts.models import User
from apps.salons.models import Salon, SalonMembership
from apps.customers.models import Customer
from apps.audit.models import AuditLog
from apps.core.management.commands.seed_owner_salon import synthetic_phone
from apps.core.utils.phone import normalize_iran_mobile

pytestmark = [pytest.mark.django_db, pytest.mark.skipif(connection.vendor != 'sqlite', reason='Owner QA commands intentionally require SQLite')]

@pytest.fixture
def owned_salon(settings):
    settings.ALLOW_DEMO_SEED = True
    settings.BEAUTYOS_AUTOMATION_SEND_ENABLED = False
    settings.BEAUTYOS_SMS_PROVIDER = "apps.accounts.sms.DevSMSProvider"
    owner = User.objects.create_user("09120000001")
    salon = Salon.objects.create(name="QA", business_type="beauty_women")
    SalonMembership.objects.create(user=owner, salon=salon, role="owner")
    return owner, salon

def test_dry_run_is_read_only(owned_salon):
    owner, salon = owned_salon
    call_command("seed_owner_salon", phone=owner.phone, dry_run=True)
    assert not Customer.objects.filter(salon=salon).exists()
    assert SalonMembership.objects.filter(salon=salon).count() == 1

def test_synthetic_phone_not_valid(owned_salon):
    _, salon = owned_salon
    assert synthetic_phone(salon, 1) != synthetic_phone(salon, 2)
    with pytest.raises(ValueError):
        normalize_iran_mobile(synthetic_phone(salon, 1))

def test_existing_data_refused(owned_salon):
    owner, salon = owned_salon
    Customer.objects.create(salon=salon, full_name="Existing", phone="QA-existing")
    with pytest.raises(CommandError):
        call_command("seed_owner_salon", phone=owner.phone)
    assert Customer.objects.filter(salon=salon).count() == 1

def test_full_seed_and_cleanup(owned_salon):
    owner, salon = owned_salon
    other = Salon.objects.create(name="Other")
    existing = Customer.objects.create(salon=other, full_name="Other", phone="QA-other")
    call_command("seed_owner_salon", phone=owner.phone, validate_only=True)
    assert not Customer.objects.filter(salon=salon).exists()
    call_command("seed_owner_salon", phone=owner.phone)
    assert Customer.objects.filter(salon=salon).count() == 12
    batch = AuditLog.objects.get(salon=salon, entity_type="owner_qa_batch")
    total = sum(len(spec["ids"]) for spec in batch.metadata["created"].values()) + len(batch.metadata["users"]) + 1
    assert total <= 500
    with pytest.raises(CommandError):
        call_command("seed_owner_salon", phone=owner.phone)
    call_command("cleanup_owner_salon", phone=owner.phone, dry_run=True)
    assert Customer.objects.filter(salon=salon).count() == 12
    call_command("cleanup_owner_salon", phone=owner.phone, confirm=True)
    assert not Customer.objects.filter(salon=salon).exists()
    assert Customer.objects.filter(pk=existing.pk, salon=other).exists()
    assert SalonMembership.objects.filter(salon=salon, user=owner).exists()
