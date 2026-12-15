import pytest
from uuid import uuid4
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.expenses.models import Expense
from django.db.models import Sum
from apps.salons.models import SalonMembership, SupportSalary, SupportSalaryPayment, SupportLeave, SupportShift

@pytest.mark.django_db
def test_support_employment(client, salon, owner_membership):
    worker=User.objects.create_user(phone="+989121234561",full_name="خدمات")
    member=SalonMembership.objects.create(salon=salon,user=worker,role=SalonMembership.Role.SUPPORT)
    day=timezone.localdate().isoformat()
    client.force_login(worker)
    home=reverse("dashboard:home")
    manage=reverse("dashboard:support_manage",args=[member.pk])
    assert client.get(manage).status_code==403
    assert client.post(home,{"action":"leave","start_date":day,"end_date":day,"reason":"مرخصی"}).status_code==302
    leave=SupportLeave.objects.get(member=member)
    client.force_login(owner_membership.user)
    assert client.post(manage,{"action":"shift","day":day,"start_time":"08:00","end_time":"16:00"}).status_code==302
    assert SupportShift.objects.filter(member=member).exists()
    client.post(manage,{"action":"review","item":leave.pk,"decision":"approved"})
    leave.refresh_from_db()
    assert leave.status=="approved"
    client.post(manage,{"action":"salary","period":day,"amount_toman":1000})
    salary=SupportSalary.objects.get(member=member)
    assert not Expense.scoped(salon).filter(category=Expense.Category.PAYROLL).exists()
    key=str(uuid4())
    data={"action":"payment","item":salary.pk,"amount_toman":400,"request_key":key}
    client.post(manage,data);client.post(manage,data)
    assert SupportSalaryPayment.objects.filter(salary=salary).count()==1
    client.post(manage,{**data,"amount_toman":700,"request_key":str(uuid4())})
    assert salary.balance==600
    expenses=Expense.scoped(salon).filter(category=Expense.Category.PAYROLL)
    assert expenses.count()==1
    payment=SupportSalaryPayment.objects.get(salary=salary)
    assert payment.expense_id==expenses.get().pk
    assert payment.expense.amount_toman==400
    assert payment.expense.expense_date==timezone.localdate()
    client.post(manage,{**data,"amount_toman":600,"request_key":str(uuid4())})
    assert expenses.count()==2
    assert expenses.aggregate(total=Sum("amount_toman"))["total"]==1000
    assert salary.balance==0
    report=client.get(reverse("expenses:overview"),{"category":"payroll","day":day})
    assert report.status_code==200
    assert report.context["expense_total"]==1000
    client.force_login(worker)
    assert client.get(home).status_code==200
