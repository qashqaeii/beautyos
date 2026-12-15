from uuid import uuid4
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.core.widgets import JalaliDateWidget, GroupedTomanInput
from apps.expenses.models import Expense
from apps.audit.models import AuditLog
from apps.salons.decorators import salon_required
from apps.salons.models import SalonMembership, SupportShift, SupportLeave, SupportSalary, SupportSalaryPayment

class StyledForm(forms.Form):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for f in self.fields.values():
            f.widget.attrs.setdefault("class","input-field")

class ShiftForm(StyledForm):
    day=forms.DateField(label="روز",widget=JalaliDateWidget())
    start_time=forms.TimeField(label="شروع",widget=forms.TimeInput(attrs={"type":"time"}))
    end_time=forms.TimeField(label="پایان",widget=forms.TimeInput(attrs={"type":"time"}))
    def clean(self):
        d=super().clean()
        if d.get("start_time") and d.get("end_time") and d["end_time"]<=d["start_time"]:
            self.add_error("end_time","پایان باید بعد از شروع باشد.")
        return d

class LeaveForm(StyledForm):
    start_date=forms.DateField(label="از تاریخ",widget=JalaliDateWidget())
    end_date=forms.DateField(label="تا تاریخ",widget=JalaliDateWidget())
    reason=forms.CharField(label="دلیل مرخصی",max_length=500,widget=forms.Textarea(attrs={"rows":2}))
    def clean(self):
        d=super().clean()
        if d.get("start_date") and d.get("end_date") and (d["start_date"]<timezone.localdate() or d["end_date"]<d["start_date"]):
            self.add_error("end_date","بازه باید معتبر و از امروز به بعد باشد.")
        return d

class ReviewForm(StyledForm):
    decision=forms.ChoiceField(label="تصمیم",choices=[("approved","تأیید"),("rejected","رد")])
    review_note=forms.CharField(label="پاسخ مدیر",required=False,max_length=500)

class SalaryForm(StyledForm):
    period=forms.DateField(label="شروع دوره حقوق",widget=JalaliDateWidget())
    amount_toman=forms.IntegerField(label="حقوق دوره (تومان)",min_value=1,max_value=10**12,widget=GroupedTomanInput())
    note=forms.CharField(label="توضیح",required=False,max_length=250)

class PaymentForm(StyledForm):
    amount_toman=forms.IntegerField(label="مبلغ پرداخت (تومان)",min_value=1,max_value=10**12,widget=GroupedTomanInput())
    request_key=forms.UUIDField(widget=forms.HiddenInput)
    note=forms.CharField(label="توضیح پرداخت",required=False,max_length=250)

def context_for(member):
    today=timezone.localdate()
    return {"shifts":SupportShift.objects.filter(member=member).order_by("-day")[:60],
            "leaves":SupportLeave.objects.filter(member=member).order_by("-start_date","-pk")[:50],
            "salaries":SupportSalary.objects.filter(member=member).prefetch_related("payments").order_by("-period")[:36],
            "leave_form":LeaveForm(initial={"start_date":today,"end_date":today})}

def _managers(request):
    if request.membership.role not in (SalonMembership.Role.OWNER,SalonMembership.Role.MANAGER):
        raise PermissionDenied
    return SalonMembership.objects.filter(salon=request.salon,role=SalonMembership.Role.SUPPORT,is_active=True).select_related("user")

@salon_required
def directory(request):
    return render(request,"dashboard/support_directory.html",{"workers":_managers(request)})

@salon_required
@require_http_methods(["GET","POST"])
def manage_support(request,pk):
    member=get_object_or_404(_managers(request),pk=pk)
    url=reverse("dashboard:support_manage",args=[member.pk])
    forms_map={"shift":ShiftForm,"salary":SalaryForm,"review":ReviewForm,"payment":PaymentForm}
    if request.method=="POST":
        action=request.POST.get("action")
        if action not in forms_map and action!="remove_shift":
            raise PermissionDenied
        form=forms_map[action](request.POST) if action in forms_map else None
        if form is not None and not form.is_valid():
            messages.error(request,"؛ ".join(str(e) for errors in form.errors.values() for e in errors))
            return redirect(url)
        d=form.cleaned_data if form else {}
        raw=request.POST.get("item","")
        item=int(raw) if raw.isascii() and raw.isdigit() and len(raw)<=18 else 0
        with transaction.atomic():
            member=get_object_or_404(_managers(request).select_for_update(),pk=member.pk)
            if action=="shift":
                if SupportLeave.objects.filter(member=member,status="approved",start_date__lte=d["day"],end_date__gte=d["day"]).exists():
                    messages.error(request,"این روز در مرخصی تأییدشده است.")
                    return redirect(url)
                SupportShift.objects.update_or_create(member=member,day=d["day"],defaults={"start_time":d["start_time"],"end_time":d["end_time"]})
            elif action=="remove_shift":
                get_object_or_404(SupportShift,member=member,pk=item).delete()
            elif action=="review":
                if not review_support_leave(member, item, d["decision"], d["review_note"]):
                    messages.error(request,"مرخصی هم‌پوشان وجود دارد.")
                    return redirect(url)
            elif action=="salary":
                salary=SupportSalary.objects.filter(member=member,period=d["period"]).first()
                if salary and salary.paid>d["amount_toman"]:
                    messages.error(request,"حقوق نمی‌تواند کمتر از پرداخت ثبت‌شده باشد.")
                    return redirect(url)
                SupportSalary.objects.update_or_create(member=member,period=d["period"],defaults={"amount_toman":d["amount_toman"],"note":d["note"]})
            elif action=="payment":
                salary=get_object_or_404(SupportSalary.objects.select_for_update(),member=member,pk=item)
                if SupportSalaryPayment.objects.filter(request_key=d["request_key"]).exists():
                    messages.info(request,"این پرداخت قبلاً ثبت شده است.")
                    return redirect(url)
                if d["amount_toman"]>salary.balance:
                    messages.error(request,"مبلغ بیشتر از مانده حقوق است.")
                    return redirect(url)
                # The existing outer transaction and membership/salary locks make
                # the payment, its corresponding expense and audit entry atomic.
                expense = Expense.objects.create(
                    salon=request.salon, category=Expense.Category.PAYROLL,
                    amount_toman=d["amount_toman"], expense_date=timezone.localdate(),
                    description=("حقوق نیروی خدماتی: " + (member.user.full_name or str(member.user.phone)) +
                                 (" — " + d["note"] if d["note"] else ""))[:255],
                )
                payment = SupportSalaryPayment.objects.create(salary=salary, expense=expense, **d)
                AuditLog.objects.create(
                    salon=request.salon, actor=request.user, action=AuditLog.Action.CREATE,
                    entity_type="expense", entity_id=str(expense.pk),
                    message="ثبت خودکار هزینه پرداخت حقوق نیروی خدماتی",
                    metadata={"amount_toman":expense.amount_toman,"category":expense.category,"support_payment_id":payment.pk},
                )
        messages.success(request,"تغییرات ثبت شد.")
        return redirect(url)
    ctx=context_for(member)
    ctx.update(worker=member,shift_form=ShiftForm(initial={"day":timezone.localdate()}),salary_form=SalaryForm(initial={"period":timezone.localdate()}),review_form=ReviewForm(),payment_forms=[(s,PaymentForm(initial={"request_key":uuid4()},prefix=None)) for s in ctx["salaries"] if s.balance>0])
    return render(request,"dashboard/support_manage.html",ctx)

def employee_leave(request):
    form=LeaveForm(request.POST)
    if not form.is_valid():
        messages.error(request,"اطلاعات مرخصی معتبر نیست.")
        return
    d=form.cleaned_data
    with transaction.atomic():
        member=SalonMembership.objects.select_for_update().get(pk=request.membership.pk,role=SalonMembership.Role.SUPPORT,is_active=True)
        if SupportLeave.objects.filter(member=member,status__in=["pending","approved"],start_date__lte=d["end_date"],end_date__gte=d["start_date"]).exists():
            messages.error(request,"در این بازه درخواست مرخصی وجود دارد.")
            return
        SupportLeave.objects.create(member=member,**d)
    messages.success(request,"درخواست مرخصی ثبت شد.")


def review_support_leave(member, item, decision, note):
    """Called with the employee membership locked in an atomic transaction."""
    leave = get_object_or_404(SupportLeave, member=member, pk=item, status="pending")
    if decision == "approved" and SupportLeave.objects.filter(
        member=member, status="approved", start_date__lte=leave.end_date,
        end_date__gte=leave.start_date,
    ).exists():
        return False
    leave.status = decision
    leave.review_note = note
    leave.save(update_fields=["status", "review_note", "updated_at"])
    return True
