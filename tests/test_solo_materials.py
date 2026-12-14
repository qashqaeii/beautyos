from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.inventory.models import InventoryItem, StockMovement
from apps.inventory.solo_purchase import purchase_suggestion
from apps.inventory.solo_forecast import stock_coverage, stock_forecast
from apps.inventory.solo_consumption import consumption_review
from apps.dashboard.role_services import day_bounds


@pytest.mark.parametrize("quantity,minimum,unit,price,expected,cost", [
    ("120","250",InventoryItem.Unit.ML,800,Decimal("380"),304000),
    ("1.5","2",InventoryItem.Unit.PIECE,100,Decimal("3"),300),
    ("0","3",InventoryItem.Unit.PACK,0,Decimal("6"),None),
    ("0","0",InventoryItem.Unit.GRAM,100,None,None),
    ("-1","3",InventoryItem.Unit.GRAM,100,None,None),
])
def test_purchase_suggestion(quantity, minimum, unit, price, expected, cost):
    item = InventoryItem(quantity=Decimal(quantity), minimum_quantity=Decimal(minimum),
                         unit=unit, purchase_price_toman=price)
    row = purchase_suggestion(item)
    assert row["quantity"] == expected
    assert row["estimated_cost"] == cost


def test_healthy_stock_has_no_purchase_suggestion():
    assert purchase_suggestion(InventoryItem(quantity=Decimal(10), minimum_quantity=Decimal(2))) is None


def test_coverage_history_guards():
    start = timezone.now() - timedelta(days=30)
    item = InventoryItem(quantity=Decimal(350), created_at=start-timedelta(days=1))
    assert stock_coverage(item, {"quantity": Decimal(1500), "active_days": 3}, start=start) == {"state":"soon","days":7}
    assert stock_coverage(item, {"quantity": Decimal(1500), "active_days": 2}, start=start)["state"] == "insufficient"
    item.created_at = start + timedelta(days=1)
    assert stock_coverage(item, {"quantity": Decimal(1500), "active_days": 3}, start=start)["state"] == "insufficient"
    item.quantity = Decimal(0)
    assert stock_coverage(item, None, start=start) == {"state":"out","days":0}
    item.quantity = Decimal(-1)
    assert stock_coverage(item, None, start=start)["state"] == "check_stock"


@pytest.mark.django_db
def test_consumption_and_coverage_boundaries(salon, salon_b):
    today = timezone.localdate()
    start, _ = day_bounds(today-timedelta(days=30))
    end, _ = day_bounds(today)
    item = InventoryItem.objects.create(salon=salon, name="مواد", quantity=Decimal(350), unit=InventoryItem.Unit.ML)
    foreign = InventoryItem.objects.create(salon=salon_b, name="مواد دیگر", quantity=100)
    InventoryItem.objects.filter(pk=item.pk).update(created_at=start-timedelta(days=1))
    item.refresh_from_db()

    def movement(owner, product, at, quantity, kind="out"):
        row = StockMovement.objects.create(salon=owner, item=product, kind=kind, quantity=quantity)
        StockMovement.objects.filter(pk=row.pk).update(created_at=at)

    for offset in (0, 5, 29):
        movement(salon, item, start+timedelta(days=offset,hours=1), 500)
    movement(salon, item, start-timedelta(seconds=1), 999)
    movement(salon, item, end, 999)
    movement(salon, item, start+timedelta(hours=2), 999, "in")
    movement(salon_b, foreign, start+timedelta(hours=1), 999)
    before = StockMovement.objects.count()
    report = consumption_review(salon, items=[item, foreign], today=today)
    assert set(report["rows"]) == {item.pk}
    assert report["rows"][item.pk]["quantity"] == Decimal(1500)
    assert report["rows"][item.pk]["daily_average"] == Decimal(50)
    assert report["unpriced_events"] == 3
    result = stock_forecast(salon, items=[item, foreign], today=today)
    assert result["rows"] == {item.pk: {"state":"soon","days":7}}
    assert result["soon_count"] == 1
    assert StockMovement.objects.count() == before
    item.refresh_from_db()
    assert item.quantity == Decimal(350)


@pytest.mark.django_db
def test_material_transaction_idempotency_and_historical_cost(salon, salon_b, owner_membership):
    from uuid import uuid4
    from django.core.exceptions import ValidationError
    from apps.appointments.models import Appointment
    from apps.customers.models import Customer
    from apps.finance.models import MaterialCost
    from apps.finance.stock_finance import consume_material
    from apps.services.models import Service
    from apps.staff.models import StaffProfile

    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership,
        defaults={"display_name": "مالک"})
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115533")
    service = Service.objects.create(salon=salon, name="رنگ", duration_minutes=60, price_toman=600000)
    start, end = day_bounds(timezone.localdate()-timedelta(days=1))
    visit = Appointment.objects.create(salon=salon, staff=staff, customer=customer, service=service,
        start_at=start+timedelta(hours=10), end_at=start+timedelta(hours=11),
        completed_at=start+timedelta(hours=11), status=Appointment.Status.COMPLETED, price_toman=600000)
    item = InventoryItem.objects.create(salon=salon, name="رنگ", quantity=100, unit=InventoryItem.Unit.GRAM, purchase_price_toman=2000)
    foreign = InventoryItem.objects.create(salon=salon_b, name="رنگ دیگر", quantity=100, purchase_price_toman=2000)
    no_price = InventoryItem.objects.create(salon=salon, name="بدون قیمت", quantity=100)
    low = InventoryItem.objects.create(salon=salon, name="کمبود", quantity=1, purchase_price_toman=100)
    args = dict(salon=salon, appointment_id=visit.pk, item_id=item.pk,
                quantity="12.50", request_key=uuid4(), actor=owner_membership.user)
    row = consume_material(**args)
    assert row.cost_toman == 25000
    assert consume_material(**args).pk == row.pk
    for changes in ({"quantity": "13"}, {"request_key": uuid4()},
                    {"item_id": foreign.pk, "request_key": uuid4()},
                    {"item_id": no_price.pk, "request_key": uuid4()},
                    {"item_id": low.pk, "request_key": uuid4()},
                    {"salon": salon_b, "request_key": uuid4()}):
        with pytest.raises(ValidationError):
            consume_material(**{**args, **changes})
    item.refresh_from_db()
    assert item.quantity == Decimal("87.50")
    assert MaterialCost.scoped(salon).count() == 1
    assert StockMovement.scoped(salon).count() == 1
    for other, expected in ((foreign, 100), (no_price, 100), (low, 1)):
        other.refresh_from_db()
        assert other.quantity == expected
    InventoryItem.objects.filter(pk=item.pk).update(purchase_price_toman=4000)
    row.refresh_from_db()
    assert row.unit_cost_toman == 2000 and row.cost_toman == 25000
    from apps.finance.dashboard import finance_dashboard
    day = timezone.localdate()-timedelta(days=1)
    report = finance_dashboard(salon, {"start_dt":start,"end_dt":end,"start_date":day,"end_date":day},
                               include_current_balances=False)
    result = report["service_rows"][0]
    assert result["materials"] == 25000
    assert result["after_materials"] == 575000
    assert result["material_recorded_count"] == 1
    assert result["material_coverage_percent"] == 100
    assert report["service_material_total"] == 25000


@pytest.mark.django_db
def test_service_suggestions_and_quick_form_security(client, salon, salon_b, owner_membership):
    from uuid import uuid4
    from django.urls import reverse
    from apps.appointments.models import Appointment
    from apps.customers.models import Customer
    from apps.finance.models import MaterialCost
    from apps.finance.stock_finance import consume_material
    from apps.inventory.solo_service_materials import service_material_suggestions
    from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
    from apps.services.models import Service
    from apps.staff.models import StaffProfile

    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-material-test", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active",
        starts_at=now-timedelta(days=1), ends_at=now+timedelta(days=30))
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership,
        defaults={"display_name":"مالک"})
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115534")
    service = Service.objects.create(salon=salon, name="رنگ", duration_minutes=60, price_toman=600000)
    item = InventoryItem.objects.create(salon=salon, name="رنگ", unit=InventoryItem.Unit.GRAM,
        quantity=1000, purchase_price_toman=100)
    rare = InventoryItem.objects.create(salon=salon, name="ماده اختیاری", quantity=100, purchase_price_toman=100)
    foreign = InventoryItem.objects.create(salon=salon_b, name="کالای خارجی", quantity=100, purchase_price_toman=100)

    def visit(offset):
        start, _ = day_bounds(timezone.localdate()-timedelta(days=offset))
        at = start+timedelta(hours=10)
        return Appointment.objects.create(salon=salon, customer=customer, staff=staff, service=service,
            start_at=at, end_at=at+timedelta(hours=1), completed_at=at+timedelta(hours=1),
            price_toman=600000, status=Appointment.Status.COMPLETED)

    target = visit(0)
    other = visit(0)
    for offset, quantity in ((1,10),(2,20),(3,100)):
        appt = visit(offset)
        row = consume_material(salon=salon, appointment_id=appt.pk, item_id=item.pk, quantity=quantity,
            request_key=uuid4(), actor=owner_membership.user)
        StockMovement.objects.filter(pk=row.movement_id).update(created_at=appt.completed_at)
        if offset == 1:
            row = consume_material(salon=salon, appointment_id=appt.pk, item_id=rare.pk, quantity=1,
                request_key=uuid4(), actor=owner_membership.user)
            StockMovement.objects.filter(pk=row.movement_id).update(created_at=appt.completed_at)

    suggestions = service_material_suggestions(salon, target)
    assert len(suggestions) == 1
    assert suggestions[0]["item"].pk == item.pk
    assert suggestions[0]["quantity"] == Decimal(20)
    assert suggestions[0]["available"]
    assert service_material_suggestions(salon_b, target) == []
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    url = reverse("finance:materials") + f"?appointment={target.pk}&origin=solo"
    response = client.get(url + f"&suggested_item={item.pk}")
    assert response.status_code == 200
    assert response.context["consume_form"].initial["quantity"] == Decimal(20)
    assert response.context["consume_form"].fields["appointment"].disabled
    before = MaterialCost.objects.count()
    data = {"action":"consume","appointment":other.pk,"item":item.pk,"quantity":"20","request_key":str(uuid4())}
    assert client.post(url, data).status_code == 404
    assert client.get(reverse("finance:materials")+"?appointment=invalid").status_code == 404
    response = client.post(url, {**data,"appointment":target.pk,"item":foreign.pk})
    assert response.status_code == 200
    assert response.context["consume_form"].errors
    assert MaterialCost.objects.count() == before
    response = client.post(url, {**data,"appointment":target.pk})
    assert response.status_code == 302
    assert MaterialCost.scoped(salon).filter(appointment=target, movement__item=item).count() == 1
    assert not MaterialCost.scoped(salon).filter(appointment=other).exists()
    assert service_material_suggestions(salon, target) == []


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("same_request", [True, False])
def test_concurrent_material_consumption(salon, owner_membership, same_request):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from uuid import uuid4
    from django.core.exceptions import ValidationError
    from django.db import connection, connections, close_old_connections
    from apps.appointments.models import Appointment
    from apps.customers.models import Customer
    from apps.finance.models import MaterialCost
    from apps.finance.stock_finance import consume_material
    from apps.services.models import Service
    from apps.staff.models import StaffProfile

    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row-level locks")
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership,
        defaults={"display_name":"مالک"})
    customer = Customer.objects.create(salon=salon, full_name="مشتری همزمان", phone="+989121115535")
    service = Service.objects.create(salon=salon, name="خدمت", duration_minutes=60, price_toman=100000)
    at = timezone.now()-timedelta(hours=2)
    appointment = Appointment.objects.create(salon=salon, staff=staff, customer=customer, service=service,
        start_at=at, end_at=at+timedelta(hours=1), completed_at=at+timedelta(hours=1),
        price_toman=100000, status=Appointment.Status.COMPLETED)
    item = InventoryItem.objects.create(salon=salon, name="مواد همزمان", quantity=10, purchase_price_toman=100)
    first_key = uuid4()
    keys = [first_key, first_key if same_request else uuid4()]
    barrier = Barrier(2)

    def worker(key):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            row = consume_material(salon=salon, appointment_id=appointment.pk, item_id=item.pk,
                quantity=7, request_key=key, actor=owner_membership.user)
            return ("ok", row.pk)
        except ValidationError:
            return ("rejected", None)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(worker, keys))
    item.refresh_from_db()
    assert item.quantity == Decimal(3)
    assert MaterialCost.scoped(salon).count() == 1
    assert StockMovement.scoped(salon).count() == 1
    if same_request:
        assert results[0] == results[1] and results[0][0] == "ok"
    else:
        assert sorted(row[0] for row in results) == ["ok", "rejected"]
