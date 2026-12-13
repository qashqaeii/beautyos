from uuid import uuid4
from datetime import date
from django.http import HttpResponse
import csv

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.audit.models import AuditLog
from apps.commissions.models import CommissionSettlement
from apps.core.forms import PersianForm
from apps.core.fields import TomanAmountField
from apps.expenses.models import Expense
from apps.finance.ledger import MAX_MONEY, payment_refunded, post_movement, refund_payment
from apps.finance.models import AccountMovement, FinancialAccount, Payment, Refund, SalonDebtPayment, AccountDefault
from apps.finance.ledger import configure_account, set_default_account, allocate_default_receipts, historical_balances
from apps.packages.models import CustomerPackage
from apps.salons.decorators import salon_required
from apps.salons.permissions_policy import P_FINANCE_REPORTS, require_permission


class StyledForm(PersianForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for field in self.visible_fields():
            field.field.widget.attrs["class"]="input-field"


class AccountForm(StyledForm):
    name=forms.CharField(max_length=100,label="نام حساب")
    kind=forms.ChoiceField(choices=[("cash","صندوق نقدی"),("bank","حساب بانکی")],label="نوع حساب")
    opening_toman=TomanAmountField(min_value=0,max_value=MAX_MONEY,label="موجودی ابتدای دوره (تومان)")
    opening_day=forms.DateField(label="تاریخ شروع ثبت",initial=timezone.localdate)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["opening_day"].widget.attrs["portal_target"]="#account-create-dialog"
        self.fields["name"].widget.attrs["placeholder"]="مثلاً صندوق پذیرش"


class MovementForm(StyledForm):
    request_key=forms.UUIDField(widget=forms.HiddenInput)
    kind=forms.ChoiceField(label="نوع گردش",choices=[("transfer","انتقال بین حساب‌ها"),("other_in","سایر ورود وجه"),("other_out","سایر خروج وجه")])
    from_account=forms.ModelChoiceField(queryset=FinancialAccount.objects.none(),required=False,label="از حساب")
    to_account=forms.ModelChoiceField(queryset=FinancialAccount.objects.none(),required=False,label="به حساب")
    amount=TomanAmountField(min_value=1,max_value=MAX_MONEY,label="مبلغ (تومان)")
    note=forms.CharField(required=False,max_length=255,label="توضیح")
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,**kwargs)
        for key in ("from_account","to_account"):
            self.fields[key].queryset=FinancialAccount.scoped(salon).filter(is_active=True).order_by("name")
            self.fields[key].label_from_instance=lambda obj: obj.name
            self.fields[key].empty_label="انتخاب حساب"


class PostingForm(StyledForm):
    request_key=forms.UUIDField(widget=forms.HiddenInput)
    event=forms.ChoiceField(label="سند ثبت‌شده")
    account=forms.ModelChoiceField(queryset=FinancialAccount.objects.none(),label="حساب")
    def __init__(self,*args,salon,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["account"].queryset=FinancialAccount.scoped(salon).filter(is_active=True).order_by("name")
        self.fields["account"].label_from_instance=lambda obj: obj.name
        self.fields["account"].empty_label="انتخاب حساب"
        sources=[("payment",Payment.scoped(salon).filter(paid_amount_toman__gt=0).exclude(status=Payment.Status.REFUNDED),"دریافت مشتری","paid_amount_toman",True),
          ("refund",Refund.scoped(salon),"استرداد","amount_toman",False),
          ("expense",Expense.scoped(salon).filter(amount_toman__gt=0),"هزینه","amount_toman",False),
          ("commission",CommissionSettlement.scoped(salon),"تسویه متخصص","amount_toman",False),
          ("debt",SalonDebtPayment.scoped(salon),"پرداخت بدهی","amount_toman",False),
          ("package",CustomerPackage.scoped(salon).filter(price_paid_toman__gt=0),"فروش پکیج","price_paid_toman",True)]
        from apps.finance.models import StaffPeriodPayment
        sources.extend([("staff_period",StaffPeriodPayment.scoped(salon).exclude(kind="rent"),"حقوق متخصص","amount_toman",False),("staff_period",StaffPeriodPayment.scoped(salon).filter(kind="rent"),"دریافت اجاره","amount_toman",True)])
        from apps.staff.models import GuestVisitPayment
        sources.extend([("guest_visit",GuestVisitPayment.scoped(salon).filter(obligation__kind="fixed"),"پرداخت دستمزد مهمان","amount_toman",False),("guest_visit",GuestVisitPayment.scoped(salon).filter(obligation__kind="rent"),"دریافت اجاره مهمان","amount_toman",True)])
        self.directions={}
        self.documents=[]
        self.unposted_count=0
        choices=[]
        for key,qs,label,field,inbound in sources:
            posted=AccountMovement.scoped(salon).filter(source_kind=key,source_id__isnull=False).values("source_id")
            pending=qs.exclude(pk__in=posted)
            self.unposted_count += pending.count()
            for obj in pending.order_by("-created_at","-pk")[:30]:
                val=f"{key}:{obj.pk}"
                choices.append((val,f"{label} #{obj.pk} — {getattr(obj,field):,} تومان"))
                self.directions[val]=inbound
                from apps.finance.ledger import source_event
                try:
                    amount, day, direction, method = source_event(salon,key,obj.pk)
                except ValidationError:
                    continue
                self.documents.append({"value":val,"label":label,"pk":obj.pk,"amount":amount,"day":day,"inbound":direction,"method":method or "", "person": str(obj.customer) if key=="payment" else ""})
        # Bound retries may refer to a just-posted document. The service revalidates the source.
        if self.is_bound:
            event=self.data.get("event","")
            if event not in self.directions:
                try:
                    kind,pk=event.split(":")
                    if kind in {s[0] for s in sources} and 0<int(pk)<=MAX_MONEY:
                        choices.append((event,event))
                        from apps.finance.ledger import source_event
                        try:
                            self.directions[event]=source_event(salon,kind,int(pk))[2]
                        except ValidationError:
                            choices.pop()
                except (ValueError,TypeError):
                    pass
        self.fields["event"].choices=[("", "انتخاب سند")] + choices


class RefundForm(StyledForm):
    request_key=forms.UUIDField(widget=forms.HiddenInput)
    amount=TomanAmountField(min_value=1,max_value=MAX_MONEY,label="مبلغ استرداد (تومان)")
    reason=forms.CharField(max_length=255,label="علت استرداد")


@salon_required
@require_permission(P_FINANCE_REPORTS)
@require_http_methods(["GET","POST"])
def accounts_view(request):
    salon=request.salon
    action=request.POST.get("action")
    operation_error=""
    account_form=AccountForm(request.POST if action=="account" else None,auto_id="account_%s")
    movement=MovementForm(request.POST if action=="movement" else None,salon=salon,initial={"request_key":uuid4()},auto_id="movement_%s")
    posting=PostingForm(request.POST if action=="posting" else None,salon=salon,initial={"request_key":uuid4()},auto_id="posting_%s")
    if request.method=="POST":
        if action in ("edit_account","default_account","allocate_defaults","bulk_post"):
            try:
                if action=="edit_account":
                    account=get_object_or_404(FinancialAccount.scoped(salon),pk=request.POST.get("account_id"))
                    if request.POST.get("active")!="1" and request.POST.get("confirm_deactivate")!="1":
                        raise ValidationError("غیرفعال‌سازی را تأیید کنید.")
                    configure_account(salon=salon,account_id=account.pk,name=request.POST.get("name",""),active=request.POST.get("active")=="1",actor=request.user)
                    messages.success(request,"حساب به‌روزرسانی شد.")
                elif action=="default_account":
                    with transaction.atomic():
                        for method in ("cash","card","transfer"):
                            raw=request.POST.get("default_"+method,"")
                            if raw:
                                if not raw.isascii() or not raw.isdecimal() or len(raw)>19 or int(raw)>MAX_MONEY:
                                    raise ValidationError("شناسه حساب معتبر نیست.")
                                set_default_account(salon=salon,method=method,account_id=int(raw),actor=request.user)
                            else:
                                existing=AccountDefault.scoped(salon).filter(method=method).first()
                                if existing:
                                    AuditLog.objects.create(salon=salon,actor=request.user,action=AuditLog.Action.CREATE,entity_type="account_default",entity_id=str(existing.pk),message="حذف حساب پیش‌فرض",metadata={"method":method,"account_id":existing.account_id})
                                    existing.delete()
                    messages.success(request,"تنظیمات حساب‌های پیش‌فرض ذخیره شد.")
                elif action=="allocate_defaults":
                    if request.POST.get("confirmed")!="1":
                        raise ValidationError("تأیید تخصیص الزامی است.")
                    done, skipped=allocate_default_receipts(salon=salon,actor=request.user)
                    messages.success(request,f"{done} سند تخصیص یافت؛ {skipped} سند نیازمند بررسی است.")
                else:
                    account=get_object_or_404(FinancialAccount.scoped(salon).filter(is_active=True),pk=request.POST.get("account_id"))
                    from apps.finance.ledger import source_event
                    events=list(dict.fromkeys(request.POST.getlist("events")))
                    if not events or len(events)>200:
                        raise ValidationError("بین یک تا ۲۰۰ سند انتخاب کنید.")
                    with transaction.atomic():
                        for event in events:
                            kind, raw=event.split(":")
                            pk=int(raw)
                            _, _, inbound, _=source_event(salon,kind,pk)
                            post_movement(salon=salon,kind=kind,source_id=pk,to_id=account.pk if inbound else None,from_id=None if inbound else account.pk,request_key=uuid4(),actor=request.user)
                    messages.success(request,"اسناد انتخابی تخصیص یافتند.")
            except (ValidationError, ValueError, IntegrityError, FinancialAccount.DoesNotExist) as exc:
                operation_error="؛ ".join(exc.messages) if isinstance(exc,ValidationError) else "اطلاعات عملیات معتبر نیست."
            else:
                return redirect("finance:accounts")
        if action=="account" and account_form.is_valid():
            d=account_form.cleaned_data
            if d["opening_day"]>timezone.localdate():
                account_form.add_error("opening_day","تاریخ شروع نباید در آینده باشد.")
            else:
                try:
                    with transaction.atomic():
                        row=FinancialAccount.objects.create(salon=salon,**d)
                        AuditLog.objects.create(salon=salon,actor=request.user,action=AuditLog.Action.CREATE,
                            entity_type="financial_account",entity_id=str(row.pk),message="ایجاد حساب مالی")
                except IntegrityError:
                    account_form.add_error("name","این نام حساب قبلاً ثبت شده است.")
                else:
                    return redirect("finance:accounts")
        if action=="movement" and movement.is_valid():
            d=movement.cleaned_data
            try:
                post_movement(salon=salon,kind=d["kind"],from_id=d["from_account"].pk if d["from_account"] else None,
                    to_id=d["to_account"].pk if d["to_account"] else None,amount=d["amount"],note=d["note"],request_key=d["request_key"],actor=request.user)
            except ValidationError as exc:
                movement.add_error(None,exc)
            else:
                return redirect("finance:accounts")
        if action=="posting" and posting.is_valid():
            d=posting.cleaned_data
            kind,pk=d["event"].split(":")
            inbound=posting.directions[d["event"]]
            try:
                post_movement(salon=salon,kind=kind,source_id=int(pk),to_id=d["account"].pk if inbound else None,
                    from_id=None if inbound else d["account"].pk,request_key=d["request_key"],actor=request.user)
            except ValidationError as exc:
                posting.add_error(None,exc)
            else:
                return redirect("finance:accounts")
    movements=AccountMovement.scoped(salon).select_related("from_account","to_account")
    incoming=dict(movements.exclude(to_account=None).values("to_account_id").annotate(total=Sum("amount_toman")).values_list("to_account_id","total"))
    outgoing=dict(movements.exclude(from_account=None).values("from_account_id").annotate(total=Sum("amount_toman")).values_list("from_account_id","total"))
    accounts=[]
    for account in FinancialAccount.scoped(salon).order_by("name"):
        received=incoming.get(account.pk,0)
        paid=outgoing.get(account.pk,0)
        accounts.append({"account":account,"incoming":received,"outgoing":paid,"balance":account.opening_toman+received-paid})
    active_accounts=[row for row in accounts if row["account"].is_active]
    q=request.GET.get("q","").strip()[:100]
    selected=request.GET.get("account","")
    kind=request.GET.get("kind","")
    filtered=movements
    if selected and any(str(row["account"].pk)==selected for row in accounts):
        filtered=filtered.filter(Q(from_account_id=selected)|Q(to_account_id=selected))
    else:
        selected=""
    if kind=="transfer":
        filtered=filtered.filter(source_kind="transfer")
    elif kind=="in":
        filtered=filtered.filter(from_account__isnull=True)
    elif kind=="out":
        filtered=filtered.filter(to_account__isnull=True)
    else:
        kind=""
    if q:
        filtered=filtered.filter(Q(note__icontains=q)|Q(from_account__name__icontains=q)|Q(to_account__name__icontains=q))
    range_key=request.GET.get("range","all")
    if range_key not in ("all","today","week","month","day"):
        range_key="all"
    from apps.finance.services import parse_finance_range
    range_ctx=parse_finance_range(request)
    if range_key!="all":
        filtered=filtered.filter(day__range=(range_ctx["start_date"],range_ctx["end_date"]))
    filtered=filtered.order_by("-day","-pk")
    if request.method=="GET" and request.GET.get("export")=="csv":
        response=HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"]='attachment; filename="account-movements.csv"'
        response.write("\ufeff")
        writer=csv.writer(response)
        writer.writerow(["تاریخ شمسی","مبدأ","مقصد","مبلغ (تومان)","توضیح"])
        from apps.core.utils.dates import to_jalali
        def safe(value):
            value=str(value or "")
            return "'"+value if value.lstrip().startswith(("=","+","-","@","\t","\r","\n")) else value
        for row in filtered.iterator():
            writer.writerow([to_jalali(row.day),safe(row.from_account.name if row.from_account else ""),safe(row.to_account.name if row.to_account else ""),row.amount_toman,safe(row.note)])
        return response
    print_mode=request.GET.get("print")=="1" and request.method=="GET"
    page=Paginator(filtered,5).get_page(request.GET.get("page"))
    filter_query=request.GET.copy()
    for key in ("page","print","export"):
        filter_query.pop(key,None)
    default_rows=list(AccountDefault.scoped(salon).select_related("account"))
    default_map={row.method:row.account for row in default_rows if row.account.is_active}
    default_fields=[]
    for method,label,icon in (("cash","دریافت نقدی","banknote"),("card","دریافت از کارت‌خوان","credit-card"),("transfer","انتقال بانکی","landmark")):
        field_name="default_"+method
        selected=str(default_map[method].pk) if method in default_map else ""
        if action=="default_account" and operation_error:
            selected=request.POST.get(field_name,"")
        default_fields.append({"name":field_name,"label":label,"icon":icon,"selected":selected,
            "options":[{"id":str(row["account"].pk),"name":row["account"].name} for row in active_accounts if (row["account"].kind=="cash")==(method=="cash")]})
    posted_ids=AccountMovement.scoped(salon).filter(source_kind="payment",source_id__isnull=False).values("source_id")
    smart_rows=[]
    for receipt in Payment.scoped(salon).filter(paid_amount_toman__gt=0,method__in=default_map).exclude(status=Payment.Status.REFUNDED).exclude(pk__in=posted_ids).order_by("created_at","pk").select_related("customer")[:200]:
        account=default_map[receipt.method]
        day=timezone.localdate(receipt.created_at)
        reason="تاریخ سند پیش از افتتاح حساب است." if day<account.opening_day else "نوع حساب ناسازگار است." if (receipt.method=="cash")!=(account.kind=="cash") else ""
        smart_rows.append({"receipt":receipt,"account":account,"day":day,"reason":reason})
    history=historical_balances(salon,list(filtered if print_mode else page.object_list))
    return render(request,"finance/accounts.html",{"accounts":accounts,"active_accounts":active_accounts,"defaults":default_rows,"default_fields":default_fields,"smart_rows":smart_rows,"smart_total":sum(row["receipt"].paid_amount_toman for row in smart_rows if not row["reason"]),"smart_count":sum(not row["reason"] for row in smart_rows),"bulk_documents":posting.documents,"operation_error":operation_error,"retry_account":request.POST.get("account_id",""),"retry_method":request.POST.get("method",""),"retry_name":request.POST.get("name",""),"retry_active":request.POST.get("active",""),"retry_events":request.POST.getlist("events"),"bulk_choices":posting.fields["event"].choices[1:],"account_form":account_form,
        "movement_form":movement,"posting_form":posting,"movements":history,"page":page,"print_mode":print_mode,"filter_query":filter_query.urlencode(),"range_key":range_key,"range_ctx":range_ctx,
        "cash_total":sum(row["balance"] for row in accounts if row["account"].kind=="cash"),
        "bank_total":sum(row["balance"] for row in accounts if row["account"].kind=="bank"),
        "balance_total":sum(row["balance"] for row in accounts),
        "unposted_count":posting.unposted_count,"has_cash":any(row["account"].kind=="cash" for row in accounts),"has_bank":any(row["account"].kind=="bank" for row in accounts),
        "account_balances":{str(row["account"].pk):str(row["balance"]) for row in accounts},
        "q":q,"selected_account":selected,"movement_kind":kind,
        "open_dialog":action if request.method=="POST" else ""})


@salon_required
@require_permission(P_FINANCE_REPORTS)
@require_http_methods(["GET","POST"])
def refund_view(request,payment_id):
    payment=get_object_or_404(Payment.scoped(request.salon).select_related("customer"),pk=payment_id)
    form=RefundForm(request.POST if request.method=="POST" else None,initial={"request_key":uuid4()})
    if request.method=="POST" and form.is_valid():
        try:
            refund_payment(salon=request.salon,payment_id=payment.pk,amount=form.cleaned_data["amount"],
                reason=form.cleaned_data["reason"],request_key=form.cleaned_data["request_key"],actor=request.user)
        except ValidationError as exc:
            form.add_error(None,exc)
        else:
            return redirect("finance:receipt",payment_id=payment.pk)
    return render(request,"finance/refund.html",{"payment":payment,"form":form,
        "available":max(0,payment.paid_amount_toman-payment_refunded(payment)) if payment.status!=Payment.Status.REFUNDED else 0})
