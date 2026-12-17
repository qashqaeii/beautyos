from datetime import timedelta,time
from uuid import uuid4
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.staff.models import GuestProvider,GuestVisit,GuestVisitObligation,GuestVisitPayment
from apps.platform_admin.models import SubscriptionPlan,SalonSubscription


@pytest.mark.django_db
def test_owner_financial_workspace_records_partial_payment(client,salon,owner_membership):
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="solo-guest-ui",name="Solo",product_tier="solo")
    SalonSubscription.objects.create(salon=salon,plan=plan,status="active",starts_at=now,ends_at=now+timedelta(days=30))
    guest=GuestProvider.objects.create(salon=salon,name="مهمان")
    visit=GuestVisit.objects.create(salon=salon,guest=guest,day=timezone.localdate()-timedelta(days=1),
        start_time=time(10),end_time=time(12),mode="fixed",amount=1000000)
    client.force_login(owner_membership.user)
    session=client.session
    session["active_salon_id"]=str(salon.pk)
    session.save()
    url=reverse("staff:guest_finances")
    assert client.get(url).status_code==200
    assert client.post(url,{"action":"recognize","target":visit.pk}).status_code==302
    row=GuestVisitObligation.scoped(salon).get(visit=visit)
    payload={"action":"payment","target":row.pk,"amount":"400000","request_key":str(uuid4())}
    assert client.post(url,payload).status_code==302
    assert client.post(url,payload).status_code==302
    assert GuestVisitPayment.scoped(salon).count()==1
    response=client.get(url)
    assert response.context["totals"]["fixed_due"]==600000
    assert response.context["totals"]["fixed_paid"]==400000



@pytest.mark.django_db
def test_guest_commission_ajax_is_atomic_idempotent_and_visible_in_expenses(client, salon, salon_b, owner_membership):
    from apps.commissions.models import CommissionEntry, CommissionSettlement
    from apps.expenses.models import Expense
    from apps.finance.ledger import source_event
    from apps.staff.models import StaffProfile
    from apps.audit.models import AuditLog

    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-guest-commission-ui", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    guest = GuestProvider.objects.create(salon=salon, name="مهمان پورسانتی")
    staff = StaffProfile.objects.create(salon=salon, guest=guest, display_name=guest.name)
    entry = CommissionEntry.objects.create(salon=salon, staff=staff, base_amount_toman=1000000, commission_amount_toman=400000)
    other_guest = GuestProvider.objects.create(salon=salon_b, name="مهمان سالن دیگر")
    other_staff = StaffProfile.objects.create(salon=salon_b, guest=other_guest, display_name=other_guest.name)
    CommissionEntry.objects.create(salon=salon_b, staff=other_staff, base_amount_toman=1000000, commission_amount_toman=400000)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    url = reverse("staff:guest_finances")
    payload = {"action": "settle_guest", "staff_id": staff.pk, "amount_toman": "100000",
               "request_key": str(uuid4()), "note": "پرداخت جزئی"}
    def post(**changes):
        return client.post(url, {**payload, **changes}, HTTP_ACCEPT="application/json")

    assert post(staff_id=other_staff.pk).status_code == 400
    assert post(amount_toman="400001").status_code == 400
    assert not CommissionSettlement.scoped(salon).exists()
    response = post()
    assert response.status_code == 200
    identifier = response.json()["settlement_id"]
    assert post().json()["settlement_id"] == identifier
    assert post(amount_toman="100001").status_code == 400
    assert CommissionSettlement.scoped(salon).count() == 1
    assert AuditLog.objects.filter(salon=salon, entity_type="commission_settlement", entity_id=str(identifier)).count() == 1
    entry.refresh_from_db()
    assert entry.settled_amount_toman == 100000
    assert source_event(salon, "commission", identifier)[0:3] == (100000, timezone.localdate(), False)
    assert not Expense.scoped(salon).exists()
    response = client.get(url + "?tab=commission")
    assert response.context["totals"]["commission_due"] == 300000
    assert response.context["totals"]["commission_paid"] == 100000
    assert response.context["commission_history"][0].pk == identifier
    assert b'data-guest-commission-form' in response.content
    Expense.objects.create(salon=salon, category="other", amount_toman=20000, expense_date=timezone.localdate())
    expenses = client.get(reverse("expenses:overview"))
    assert expenses.status_code == 200
    assert expenses.context["expense_total"] == 120000
    assert expenses.context["expense_count"] == 2
    assert {r["source_kind"] for r in expenses.context["expense_page"]} == {"commission", "expense"}
    filtered = client.get(reverse("expenses:overview") + "?category=guest_commission")
    assert filtered.context["expense_page"].paginator.count == 1
    assert filtered.context["expense_page"][0]["amount_toman"] == 100000
    csv = client.get(reverse("expenses:overview") + "?category=guest_commission&export=csv")
    assert "100000" in csv.content.decode("utf-8")
    assert post(request_key=str(uuid4()), amount_toman="300000").status_code == 200
    assert client.get(url).context["totals"]["commission_due"] == 0


@pytest.mark.django_db
def test_guest_commission_rolls_back_on_audit_failure(salon, owner_membership, monkeypatch):
    from apps.commissions.models import CommissionEntry, CommissionSettlement
    from apps.commissions.services import create_settlement
    from apps.staff.models import StaffProfile
    from apps.finance import ledger

    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    staff = StaffProfile.objects.create(salon=salon, guest=guest, display_name=guest.name)
    entry = CommissionEntry.objects.create(salon=salon, staff=staff, base_amount_toman=1000000, commission_amount_toman=400000)
    def fail(*args, **kwargs):
        raise RuntimeError("audit failed")
    monkeypatch.setattr(ledger, "_audit", fail)
    with pytest.raises(RuntimeError):
        create_settlement(salon, staff, 100000, request_key=uuid4(), actor=owner_membership.user)
    entry.refresh_from_db()
    assert entry.settled_amount_toman == 0
    assert not CommissionSettlement.scoped(salon).exists()
