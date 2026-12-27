from uuid import uuid4
import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from apps.core.utils.dates import jalali_month_bounds
from apps.expenses.models import Expense
from apps.finance.models import RecurringExpense, StaffPeriodPayment
from apps.finance.periods import create_agreement, open_staff_period, pay_staff_period, record_recurring_expense
from apps.staff.models import StaffProfile

@pytest.mark.django_db
def test_salary_advance_and_recurring(client,salon,owner_membership):
    staff,_=StaffProfile.objects.get_or_create(salon=salon,membership=owner_membership)
    today=timezone.localdate()
    actor=owner_membership.user
    create_agreement(salon=salon,staff_id=staff.pk,month=today,mode="hybrid",amount=1000000,actor=actor)
    row=open_staff_period(salon=salon,staff_id=staff.pk,month=today,actor=actor)
    assert open_staff_period(salon=salon,staff_id=staff.pk,month=today,actor=actor).pk==row.pk
    args=dict(salon=salon,period_id=row.pk,kind="advance",amount=300000,note="",request_key=uuid4(),actor=actor)
    pay=pay_staff_period(**args)
    assert pay_staff_period(**args).pk==pay.pk
    with pytest.raises(ValidationError): pay_staff_period(**{**args,"amount":800000,"request_key":uuid4()})
    assert StaffPeriodPayment.scoped(salon).count()==1
    schedule=RecurringExpense.objects.create(salon=salon,title="اجاره",category="rent",amount_toman=200000,next_due=today,day_of_month=1)
    first=record_recurring_expense(salon=salon,schedule_id=schedule.pk,expected_due=today,actor=actor)
    assert record_recurring_expense(salon=salon,schedule_id=schedule.pk,expected_due=today,actor=actor).pk==first.pk
    assert Expense.scoped(salon).count()==1
    schedule.refresh_from_db()
    assert schedule.next_due>today
    client.force_login(actor)
    assert client.get(reverse("finance:staff_finance")).status_code==200
    assert client.get(reverse("finance:recurring")).status_code==200


@pytest.mark.django_db
def test_recurring_management_actions_preserve_posted_expenses(client, salon, owner_membership):
    actor = owner_membership.user
    client.force_login(actor)
    today = timezone.localdate()
    schedule = RecurringExpense.objects.create(
        salon=salon, title="اجاره سالن", category="rent",
        amount_toman=200000, next_due=today, day_of_month=1,
    )
    url = reverse("finance:recurring")
    response = client.get(url)
    assert response.status_code == 200
    assert response.context["recurring_stats"]["active"] == 1
    assert "دسته‌بندی" in response.content.decode()
    assert "اجاره سالن" in response.content.decode()

    payload = {"schedule": schedule.pk, "due": today.isoformat()}
    assert client.post(url, {**payload, "action": "pause"}).status_code == 302
    schedule.refresh_from_db()
    assert not schedule.is_active
    assert client.post(url, {**payload, "action": "record"}).status_code == 200
    assert not Expense.scoped(salon).exists()
    assert client.post(url, {**payload, "action": "resume"}).status_code == 302

    edit = {**payload, "action": "edit", "title": "اجاره جدید", "category": "rent",
            "amount_toman": "350000", "next_due": today.isoformat()}
    response = client.post(url, {**edit, "amount_toman": "0"})
    assert response.status_code == 200
    assert response.context["schedules"][0].edit_form.errors
    assert client.post(url, edit).status_code == 302
    schedule.refresh_from_db()
    assert schedule.title == "اجاره جدید"
    assert schedule.amount_toman == 350000
    assert schedule.day_of_month == 1  # An unchanged date preserves the original monthly anchor.

    assert client.post(url, {**payload, "action": "record"}).status_code == 302
    assert client.post(url, {**payload, "action": "record"}).status_code == 302
    expense = Expense.scoped(salon).get()
    assert expense.amount_toman == 350000
    assert client.post(url, edit).status_code == 200  # A stale edit cannot overwrite the advanced due date.
    schedule.refresh_from_db()
    assert schedule.next_due > today

    assert client.post(url, {**payload, "action": "delete"}).status_code == 302
    schedule.refresh_from_db()
    assert schedule.is_archived and not schedule.is_active
    assert Expense.scoped(salon).get().pk == expense.pk
    assert schedule.occurrences.count() == 1
    response = client.get(url)
    assert response.context["schedules"] == []
    assert response.context["recurring_stats"]["monthly_total"] == 0
    assert client.post(url, {**payload, "action": "resume"}).status_code == 200
    schedule.refresh_from_db()
    assert not schedule.is_active


@pytest.mark.django_db
def test_recurring_management_cannot_modify_another_salon(client, salon, salon_b, owner_membership):
    client.force_login(owner_membership.user)
    today = timezone.localdate()
    other = RecurringExpense.objects.create(
        salon=salon_b, title="هزینه سالن دیگر", category="rent",
        amount_toman=123000, next_due=today, day_of_month=1,
    )
    url = reverse("finance:recurring")
    payload = {"schedule": other.pk, "due": today.isoformat(), "title": "عنوان تغییر یافته",
               "category": "rent", "amount_toman": "999000", "next_due": today.isoformat()}
    for action in ("record", "edit", "pause", "resume", "delete"):
        response = client.post(url, {**payload, "action": action})
        assert response.status_code == 200
        assert response.context["error"]
    other.refresh_from_db()
    assert other.is_active and not other.is_archived
    assert other.title == "هزینه سالن دیگر"
    assert other.amount_toman == 123000
    assert not Expense.scoped(salon_b).exists()
