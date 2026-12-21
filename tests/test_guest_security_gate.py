from datetime import timedelta, time
from uuid import uuid4
import pytest
from django.test import override_settings
from django.core.exceptions import ValidationError, PermissionDenied
from django.utils import timezone
from apps.staff.models import GuestProvider, GuestVisit, GuestVisitPayment
from apps.staff.guest_forms import GuestVisitForm
from apps.staff.guest_booking import prepare_guest_profile, guest_booking_enabled
from apps.staff.guest_finance import recognize_visit, pay_visit
from apps.finance.periods import create_agreement


@pytest.mark.django_db
@override_settings(BEAUTYOS_GUEST_BOOKING_ENABLED=False)
def test_guest_gate_defaults_off_and_no_monthly_agreement(salon, owner_membership):
    assert not guest_booking_enabled()
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    profile = prepare_guest_profile(salon=salon, guest_id=guest.pk)
    with pytest.raises(ValidationError):
        create_agreement(salon=salon, staff_id=profile.pk, month=timezone.localdate(),
            mode="salary", amount=100000, actor=owner_membership.user)


@pytest.mark.django_db
def test_guest_form_rejects_zero_fixed_and_invalid_percent(salon):
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    data={"guest":guest.pk,"day":(timezone.localdate()+timedelta(days=1)).isoformat(),
          "start_time":"10:00","end_time":"12:00","mode":"fixed","amount":0}
    assert not GuestVisitForm(data,salon=salon).is_valid()
    assert not GuestVisitForm({**data,"mode":"percent","amount":101},salon=salon).is_valid()
    assert GuestVisitForm({**data,"mode":"percent","amount":30},salon=salon).is_valid()


@pytest.mark.django_db
def test_guest_finance_rejects_future_and_unauthorized_actor(salon, owner_membership):
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    visit = GuestVisit.objects.create(salon=salon,guest=guest,day=timezone.localdate()+timedelta(days=1),
        start_time=time(10),end_time=time(12),mode="rent",amount=100000)
    with pytest.raises(PermissionDenied):
        recognize_visit(salon=salon,visit_id=visit.pk,actor=None)
    with pytest.raises(ValidationError):
        recognize_visit(salon=salon,visit_id=visit.pk,actor=owner_membership.user)
    assert not GuestVisitPayment.scoped(salon).exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("mode", ["fixed", "rent"])
def test_guest_payment_concurrency_and_replay(salon, owner_membership, mode):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections, connection, connections
    from apps.staff.models import GuestVisitObligation

    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    guest = GuestProvider.objects.create(salon=salon, name="مهمان")
    visit = GuestVisit.objects.create(
        salon=salon, guest=guest, day=timezone.localdate()-timedelta(days=1),
        start_time=time(10), end_time=time(12), mode=mode, amount=100000,
    )
    actor = owner_membership.user

    def race(operation, inputs):
        barrier = Barrier(2)

        def worker(value):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return operation(value)
            except ValidationError:
                return None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(worker, inputs))

    recognized = race(
        lambda _: recognize_visit(salon=salon, visit_id=visit.pk, actor=actor).pk,
        [0, 1],
    )
    assert recognized[0] is not None and recognized[0] == recognized[1]
    assert GuestVisitObligation.scoped(salon).filter(visit=visit).count() == 1
    obligation_id = recognized[0]

    def pay(key, amount=70000):
        return pay_visit(
            salon=salon, obligation_id=obligation_id, amount=amount,
            request_key=key, note="", actor=actor,
        ).pk

    keys = [uuid4(), uuid4()]
    results = race(pay, keys)
    assert sum(result is not None for result in results) == 1
    winner = next(i for i, result in enumerate(results) if result is not None)
    assert pay(keys[winner]) == results[winner]
    with pytest.raises(ValidationError):
        pay(keys[winner], 10000)
    final_key = uuid4()
    final_results = race(lambda key: pay(key, 30000), [final_key, final_key])
    assert final_results[0] is not None and final_results[0] == final_results[1]
    payments = GuestVisitPayment.scoped(salon).filter(obligation_id=obligation_id)
    assert payments.count() == 2
    assert sum(payments.values_list("amount_toman", flat=True)) == 100000
    with pytest.raises(ValidationError):
        pay(uuid4(), 1)
