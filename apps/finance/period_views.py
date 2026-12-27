from datetime import date
from uuid import uuid4

import jdatetime
from django import forms
from apps.core.fields import TomanAmountField
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.audit.models import AuditLog
from apps.expenses.models import Expense
from apps.finance.ledger import MAX_MONEY, amount_sum
from apps.finance.ledger_views import StyledForm
from apps.finance.models import StaffAgreement, StaffPeriod, RecurringExpense
from apps.finance.periods import create_agreement, open_staff_period, pay_staff_period, record_recurring_expense
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_COMMISSION_MANAGE, P_EXPENSE_MANAGE, require_permission
from apps.staff.models import StaffProfile


class StaffForm(StyledForm):
    staff=forms.ModelChoiceField(queryset=StaffProfile.objects.none(),label="متخصص")
    month=forms.DateField(label="ماه مورد نظر (یک روز از ماه)",initial=timezone.localdate)
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["staff"].queryset=StaffProfile.scoped(salon).filter(is_deleted=False).order_by("display_name")

class AgreementForm(StaffForm):
    mode=forms.ChoiceField(choices=StaffAgreement._meta.get_field("mode").choices,label="نوع همکاری")
    amount=TomanAmountField(min_value=0,max_value=MAX_MONEY,label="حقوق یا اجاره ماهانه (تومان)",initial=0)

class PeriodPaymentForm(StyledForm):
    period=forms.ModelChoiceField(queryset=StaffPeriod.objects.none(),label="تعهد ماهانه")
    kind=forms.ChoiceField(choices=[("advance","مساعده حقوق"),("settlement","تسویه حقوق"),("rent","دریافت اجاره")],label="نوع عملیات")
    amount=TomanAmountField(min_value=1,max_value=MAX_MONEY,label="مبلغ (تومان)")
    note=forms.CharField(max_length=255,required=False,label="توضیح")
    request_key=forms.UUIDField(widget=forms.HiddenInput)
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,**kwargs)
        from apps.core.utils.dates import to_jalali
        self.fields["period"].queryset=StaffPeriod.scoped(salon).select_related("staff").order_by("-month","-pk")
        self.fields["period"].label_from_instance=lambda row:f"{row.staff.full_display_name} · {to_jalali(row.month)} · {row.get_kind_display()}"

@salon_required
@require_permission(P_COMMISSION_MANAGE)
@require_http_methods(["GET","POST"])
def staff_finance(request):
    salon=request.salon
    action=request.POST.get("action")
    agreement=AgreementForm(request.POST if action=="agreement" else None,salon=salon,auto_id="agreement_%s")
    period=StaffForm(request.POST if action=="period" else None,salon=salon,auto_id="period_%s")
    payment=PeriodPaymentForm(request.POST if action=="payment" else None,salon=salon,
        initial={"request_key":uuid4()},auto_id="payment_%s")
    if request.method=="POST":
        form={"agreement":agreement,"period":period,"payment":payment}.get(action)
        if form and form.is_valid():
            d=form.cleaned_data
            try:
                if action=="agreement": create_agreement(salon=salon,staff_id=d["staff"].pk,month=d["month"],mode=d["mode"],amount=d["amount"],actor=request.user)
                elif action=="period": open_staff_period(salon=salon,staff_id=d["staff"].pk,month=d["month"],actor=request.user)
                else: pay_staff_period(salon=salon,period_id=d["period"].pk,kind=d["kind"],amount=d["amount"],note=d["note"],request_key=d["request_key"],actor=request.user)
            except ValidationError as exc: form.add_error(None,exc)
            else: return redirect("finance:staff_finance")
    rows=[]
    for row in StaffPeriod.scoped(salon).select_related("staff").order_by("-month","-pk")[:50]:
        paid=amount_sum(row.payments.filter(salon=salon))
        rows.append({"period":row,"paid":paid,"balance":row.amount_toman-paid})
    return render(request,"finance/staff_finance.html",{"agreement_form":agreement,"period_form":period,
        "payment_form":payment,"rows":rows,"agreements":StaffAgreement.scoped(salon).select_related("staff").order_by("-effective_month","-pk")[:30]})


class RecurringForm(StyledForm):
    title = forms.CharField(max_length=120, label="عنوان هزینه")
    category = forms.ChoiceField(choices=Expense.Category.choices, label="دسته‌بندی")
    amount_toman = TomanAmountField(min_value=1, max_value=MAX_MONEY, label="مبلغ ماهانه (تومان)")
    next_due = forms.DateField(label="اولین سررسید", initial=timezone.localdate)

    def __init__(self, *args, dialog_id="recurring-create-dialog", editing=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["next_due"].widget.attrs["portal_target"] = f"#{dialog_id}"
        if editing:
            self.fields["next_due"].label = "سررسید بعدی"


def _recurring_pk(data):
    try:
        pk = int(data.get("schedule", ""))
        if 0 < pk <= MAX_MONEY:
            return pk
    except (TypeError, ValueError):
        pass
    raise ValidationError("شناسه هزینه دوره‌ای معتبر نیست.")


def _recurring_due(data):
    try:
        return date.fromisoformat(data.get("due", ""))
    except (TypeError, ValueError):
        raise ValidationError("سررسید معتبر نیست.") from None


def _recurring_audit(request, row, action, message):
    AuditLog.objects.create(
        salon=request.salon, actor=request.user, action=action,
        entity_type="recurring_expense", entity_id=str(row.pk), message=message,
    )


@salon_required
@require_permission(P_EXPENSE_MANAGE)
@require_http_methods(["GET", "POST"])
def recurring_expenses(request):
    salon = request.salon
    action = request.POST.get("action")
    today = timezone.localdate()
    form = RecurringForm(request.POST if action == "create" else None, auto_id="recurring_create_%s")
    edit_form = None
    edit_pk = None
    error = ""

    if request.method == "POST":
        if action == "create" and form.is_valid():
            d = form.cleaned_data
            if d["next_due"] < today:
                form.add_error("next_due", "اولین سررسید نباید در گذشته باشد.")
            else:
                RecurringExpense.objects.create(
                    salon=salon, day_of_month=jdatetime.date.fromgregorian(date=d["next_due"]).day, **d
                )
                return redirect("finance:recurring")
        elif action in ("record", "edit", "pause", "resume", "delete"):
            try:
                pk = _recurring_pk(request.POST)
                if action == "record":
                    record_recurring_expense(salon=salon, schedule_id=pk,
                                             expected_due=_recurring_due(request.POST), actor=request.user)
                    return redirect("finance:recurring")
                with transaction.atomic():
                    row = RecurringExpense.scoped(salon).select_for_update().filter(pk=pk, is_archived=False).first()
                    if row is None:
                        raise ValidationError("هزینه دوره‌ای یافت نشد.")
                    if action == "edit":
                        if row.next_due != _recurring_due(request.POST):
                            raise ValidationError("سررسید تغییر کرده است. دوباره فرم ویرایش را باز کنید.")
                        edit_pk = row.pk
                        edit_form = RecurringForm(request.POST, editing=True,
                            dialog_id=f"recurring-edit-{row.pk}", auto_id=f"recurring_edit_{row.pk}_%s")
                        if edit_form.is_valid():
                            d = edit_form.cleaned_data
                            if d["next_due"] != row.next_due:
                                if d["next_due"] < today:
                                    edit_form.add_error("next_due", "سررسید جدید نباید در گذشته باشد.")
                                elif row.occurrences.filter(salon=salon, due_day__gte=d["next_due"]).exists():
                                    edit_form.add_error("next_due", "سررسید باید پس از آخرین هزینه ثبت‌شده باشد.")
                            if not edit_form.errors:
                                if d["next_due"] != row.next_due:
                                    row.day_of_month = jdatetime.date.fromgregorian(date=d["next_due"]).day
                                for field, value in d.items():
                                    setattr(row, field, value)
                                row.save(update_fields=["title", "category", "amount_toman", "next_due", "day_of_month", "updated_at"])
                                _recurring_audit(request, row, AuditLog.Action.UPDATE, "ویرایش هزینه دوره‌ای")
                                return redirect("finance:recurring")
                    elif action == "delete":
                        # Keep the schedule referenced by already posted financial occurrences.
                        row.is_archived = True
                        row.is_active = False
                        row.save(update_fields=["is_archived", "is_active", "updated_at"])
                        _recurring_audit(request, row, AuditLog.Action.DELETE, "حذف یادآور هزینه دوره‌ای")
                        return redirect("finance:recurring")
                    else:
                        active = action == "resume"
                        if row.is_active != active:
                            row.is_active = active
                            row.save(update_fields=["is_active", "updated_at"])
                            _recurring_audit(request, row, AuditLog.Action.UPDATE,
                                "فعال‌سازی یادآور هزینه دوره‌ای" if active else "توقف یادآور هزینه دوره‌ای")
                        return redirect("finance:recurring")
            except ValidationError as exc:
                error = " ".join(exc.messages)

    jalali_today = jdatetime.date.fromgregorian(date=today)
    month_start = jalali_today.replace(day=1).togregorian()
    next_year = jalali_today.year + (jalali_today.month == 12)
    next_month = jalali_today.month % 12 + 1
    month_end = jdatetime.date(next_year, next_month, 1).togregorian()
    schedules = list(RecurringExpense.scoped(salon).filter(is_archived=False).order_by("next_due", "pk"))
    active = [row for row in schedules if row.is_active]
    stats = {
        "active": len(active),
        "monthly_total": sum(row.amount_toman for row in active),
        "due_this_month": sum(month_start <= row.next_due < month_end for row in active),
        "overdue": sum(row.next_due < today for row in active),
    }
    category_labels = dict(Expense.Category.choices)
    for row in schedules:
        row.category_label = category_labels.get(row.category, row.category)
        row.edit_dialog_id = f"recurring-edit-{row.pk}"
        row.edit_form = edit_form if row.pk == edit_pk else RecurringForm(
            initial={field: getattr(row, field) for field in ("title", "category", "amount_toman", "next_due")},
            editing=True, dialog_id=row.edit_dialog_id, auto_id=f"recurring_edit_{row.pk}_%s",
        )
    return render(request, "finance/recurring.html", {"form": form, "error": error,
        "schedules": schedules, "today": today, "recurring_stats": stats})
