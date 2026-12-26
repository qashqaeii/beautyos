import pytest
from apps.dashboard.bridal import BridalPackageForm, _snapshot
from apps.services.models import Service

@pytest.mark.django_db
def test_bridal_package_uses_existing_services(salon):
    service=Service.objects.create(salon=salon,name="میکاپ عروس",price_toman=1000000)
    form=BridalPackageForm({"name":"پکیج عروس","tier":"standard","services":[service.pk],"price_toman":"900000","is_active":"on"},salon=salon)
    assert form.is_valid(), form.errors
    package=form.save(commit=False)
    package.salon=salon
    package.save()
    form.save_m2m()
    snapshot=_snapshot(package)
    assert snapshot["price_toman"]==900000
    assert snapshot["services"][0]["id"]==service.pk

@pytest.mark.django_db
def test_bridal_package_requires_services(salon):
    form=BridalPackageForm({"name":"ناقص","price_toman":"100"},salon=salon)
    assert not form.is_valid()
    assert "services" in form.errors

@pytest.mark.django_db
def test_bridal_package_tier_persisted_in_snapshot(salon):
    service = Service.objects.create(salon=salon, name="شینیون", price_toman=200000)
    form = BridalPackageForm({"name": "ویژه", "tier": "vip", "services": [service.pk], "price_toman": "300000", "is_active": "on"}, salon=salon)
    assert form.is_valid(), form.errors
    package = form.save(commit=False)
    package.salon = salon
    package.save()
    form.save_m2m()
    assert _snapshot(package)["tier"] == "vip"
    assert _snapshot(package)["tier_label"] == "VIP"

@pytest.mark.django_db
def test_bridal_case_form_has_consultation_followup_fields(salon):
    from apps.dashboard.bridal import BridalCaseForm
    form = BridalCaseForm(salon=salon)
    assert "consultation_date" in form.fields
    assert "follow_up_on" in form.fields
    assert form.fields["consultation_date"].required is False
    assert form.fields["follow_up_on"].required is False

@pytest.mark.django_db
def test_bridal_contract_metadata_is_optional(salon):
    from apps.dashboard.bridal import BridalCaseForm
    form = BridalCaseForm(salon=salon)
    assert not form.fields["contract_reference"].required
    assert not form.fields["contract_signed_on"].required
    assert form.fields["contract_reference"].max_length == 80

@pytest.mark.django_db
def test_bridal_deposit_plan_does_not_create_payment(salon):
    from apps.dashboard.bridal import BridalCaseForm
    from apps.finance.models import Payment
    form = BridalCaseForm(salon=salon)
    assert "planned_deposit_toman" in form.fields
    assert "deposit_due_on" in form.fields
    assert not form.fields["planned_deposit_toman"].required
    assert Payment.objects.filter(salon=salon).count() == 0

def test_bridal_remaining_amount_never_negative():
    from apps.dashboard.models import BridalCase
    case = BridalCase(agreed_price_toman=500000)
    case.received_gross_toman = 700000
    assert case.remaining_toman == 0
    case.received_gross_toman = 200000
    assert case.remaining_toman == 300000


def test_bridal_refund_reduces_received_balance():
    from apps.dashboard.models import BridalCase
    case = BridalCase(agreed_price_toman=500000)
    case.received_gross_toman = 400000
    case.refunded_toman = 150000
    assert case.received_toman == 250000
    assert case.remaining_toman == 250000


@pytest.mark.parametrize("ready_hour,end_hour,expected", [
    (12, 11, True),
    (12, 12, True),
    (12, 13, False),
])
def test_bridal_service_must_finish_by_ready_time(ready_hour, end_hour, expected):
    from datetime import datetime, time
    from django.utils import timezone
    from apps.dashboard.bridal import _finishes_by_ready_time
    end = timezone.make_aware(datetime(2027, 1, 15, end_hour, 0))
    assert _finishes_by_ready_time(end, time(ready_hour, 0)) is expected


def test_bridal_service_without_ready_time_has_no_cutoff():
    from datetime import datetime
    from django.utils import timezone
    from apps.dashboard.bridal import _finishes_by_ready_time
    end = timezone.make_aware(datetime(2027, 1, 15, 23, 0))
    assert _finishes_by_ready_time(end, None)


def test_bridal_service_plan_index_matches_migration():
    from apps.dashboard.models import BridalServicePlan
    assert any(index.name == "bridal_staff_slot_idx" for index in BridalServicePlan._meta.indexes)
