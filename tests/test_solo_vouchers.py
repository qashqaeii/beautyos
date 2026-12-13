from datetime import timedelta
import pytest
from django.utils import timezone
from apps.customers.models import Customer
from apps.loyalty.models import LoyaltyVoucher
from apps.loyalty.benefits import available_vouchers
from apps.loyalty.solo import solo_customer_loyalty


@pytest.mark.django_db
def test_solo_voucher_balance_excludes_expired_paused_foreign_and_archived(salon,salon_b):
    today=timezone.localdate()
    customer=Customer.objects.create(salon=salon,full_name="الف",phone="+989121177701")
    other=Customer.objects.create(salon=salon_b,full_name="ب",phone="+989121177702")
    def voucher(owner, tenant, amount, days, active=True):
        return LoyaltyVoucher.objects.create(salon=tenant,customer=owner,title="اعتبار",amount_toman=amount,expires_on=today+timedelta(days=days),is_active=active)
    valid=voucher(customer,salon,50000,0)
    voucher(customer,salon,80000,-1)
    voucher(customer,salon,90000,3,False)
    voucher(other,salon_b,100000,3)
    assert list(available_vouchers(salon,customer))==[valid]
    summary=solo_customer_loyalty(salon,customer)
    assert summary["voucher_count"]==1 and summary["voucher_total"]==50000
    assert not available_vouchers(salon,other).exists()
    customer.is_deleted=True
    customer.save(update_fields=["is_deleted"])
    assert not available_vouchers(salon,customer).exists()
