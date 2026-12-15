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

class EmploymentForm(StyledForm):
    first_name = forms.CharField(label="نام", max_length=60)
    last_name = forms.CharField(label="نام خانوادگی", max_length=60)
    job_title = forms.CharField(label="عنوان شغلی", max_length=80, widget=forms.TextInput(attrs={"placeholder":"مثلاً آبدارچی یا مسئول نظافت"}))
    employment_type = forms.ChoiceField(label="نوع همکاری", choices=[("full_time","تمام‌وقت"),("part_time","پاره‌وقت"),("temporary","موقت")])
    start_date = forms.DateField(label="تاریخ شروع همکاری", required=False, widget=JalaliDateWidget(attrs={"portal_target":"#support-invite"}))
    agreed_salary_toman = forms.IntegerField(label="حقوق توافقی ماهانه (تومان)", required=False, min_value=1, max_value=10**12, widget=GroupedTomanInput())
    notes = forms.CharField(label="شرح وظایف و توضیحات", required=False, max_length=1000, widget=forms.Textarea(attrs={"rows":3}))

class SupportInviteForm(EmploymentForm):
    agreed_salary_toman = forms.IntegerField(label="حقوق توافقی ماهانه (تومان)", required=False, min_value=1, max_value=10**12, widget=GroupedTomanInput(attrs={"placeholder":"مثلاً ۱۲٬۰۰۰٬۰۰۰", "dir":"ltr"}))
    phone = forms.CharField(label="شماره موبایل", max_length=24, widget=forms.TextInput(attrs={"inputmode":"tel","autocomplete":"tel"}))
    def clean_phone(self):
        from apps.core.utils.phone import normalize_iran_mobile
        try:
            return normalize_iran_mobile(self.cleaned_data["phone"])
        except ValueError as exc:
            raise forms.ValidationError(str(exc))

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
@require_http_methods(["GET","POST"])
def directory(request):
    from django.core.paginator import Paginator
    from django.db.models import Count, Sum
    from apps.dashboard.models import ReceptionTask
    from apps.salons.invitations import create_invitation
    from apps.salons.entitlements import entitlements_for
    from apps.salons.models import SalonInvitation, SupportEmploymentProfile
    members = _managers(request).order_by("user__full_name","pk")
    if entitlements_for(request.salon).is_solo:
        raise PermissionDenied
    invite_form = SupportInviteForm()
    invite_open = False
    if request.method == "POST":
        # Never accept the requested role from the browser.
        invite_form = SupportInviteForm(request.POST)
        if invite_form.is_valid():
            try:
                with transaction.atomic():
                    d = invite_form.cleaned_data
                    invitation = create_invitation(salon=request.salon, inviter=request.user,
                        phone=d["phone"], role=SalonMembership.Role.SUPPORT,
                        invitee_first_name=d["first_name"], invitee_last_name=d["last_name"])
                    SupportEmploymentProfile.objects.create(invitation=invitation,
                        **{k:v for k,v in d.items() if k != "phone"})
            except ValueError as exc:
                invite_form.add_error("phone", str(exc))
            else:
                messages.success(request,"دعوت نیروی خدماتی ثبت شد.")
                return redirect(reverse("dashboard:support_directory")+"?tab=invites")
        invite_open = True
    now = timezone.localtime()
    today = now.date()
    workers = list(members)
    ids = [m.pk for m in workers]
    shifts = {s.member_id:s for s in SupportShift.objects.filter(member_id__in=ids,day=today)}
    on_leave = set(SupportLeave.objects.filter(member_id__in=ids,status="approved",start_date__lte=today,end_date__gte=today).values_list("member_id",flat=True))
    open_tasks = dict(ReceptionTask.scoped(request.salon).filter(assignee_id__in=[m.user_id for m in workers],completed_at__isnull=True).values("assignee_id").annotate(n=Count("pk")).values_list("assignee_id","n"))
    amounts = {x["member_id"]:x["total"] for x in SupportSalary.objects.filter(member_id__in=ids).values("member_id").annotate(total=Sum("amount_toman"))}
    paid = {x["salary__member_id"]:x["total"] for x in SupportSalaryPayment.objects.filter(salary__member_id__in=ids).values("salary__member_id").annotate(total=Sum("amount_toman"))}
    rows = []
    for member in workers:
        shift = shifts.get(member.pk)
        status = "leave" if member.pk in on_leave else "shift" if shift and shift.start_time <= now.time() < shift.end_time else "off"
        total = amounts.get(member.pk,0)
        received = paid.get(member.pk,0)
        rows.append(dict(member=member,shift=shift,status=status,tasks=open_tasks.get(member.user_id,0),
            balance=total-received,salary_status="ثبت نشده" if not total else "تسویه شده" if received==total else "پرداخت ناقص" if received else "پرداخت نشده"))
    counts = dict(active=len(rows),shift=sum(x["status"]=="shift" for x in rows),leave=len(on_leave),balance=sum(x["balance"] for x in rows))
    q = request.GET.get("q","").strip()[:160]
    state = request.GET.get("state","")
    def norm(value):
        return str(value or "").translate(str.maketrans("يىك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","ییک01234567890123456789")).replace("‌","").replace("ـ","").replace(" ","").casefold()
    digits = norm(q).replace("-","").replace("+","").replace("(","").replace(")","")
    if digits.isascii() and digits.isdigit():
        for prefix in ("0098","98","0"):
            if digits.startswith(prefix+"9"):
                digits=digits[len(prefix):]
                break
        rows = [x for x in rows if digits in norm(x["member"].user.phone)]
    elif q:
        rows = [x for x in rows if all(norm(w) in norm(x["member"].user.full_name) for w in q.split()[:8])]
    if state in ("shift","leave","off"):
        rows=[x for x in rows if x["status"]==state]
    elif state=="unpaid":
        rows=[x for x in rows if x["balance"]>0]
    invites=SalonInvitation.objects.filter(salon=request.salon,role=SalonMembership.Role.SUPPORT,status=SalonInvitation.Status.PENDING).order_by("-created_at")
    tab="invites" if request.GET.get("tab")=="invites" else "workers"
    page=Paginator(invites if tab=="invites" else rows,10).get_page(request.GET.get("page"))
    return render(request,"dashboard/support_directory.html",dict(counts=counts,page=page,q=q,state=state,tab=tab,
        invite_form=invite_form,invite_open=invite_open,invite_count=invites.filter(expires_at__gte=now).count(),now=now))


@salon_required
@require_http_methods(["GET","POST"])
def manage_support(request,pk):
    member=get_object_or_404(_managers(request),pk=pk)
    url=reverse("dashboard:support_manage",args=[member.pk])
    from apps.salons.models import SupportEmploymentProfile
    forms_map={"shift":ShiftForm,"salary":SalaryForm,"review":ReviewForm,"payment":PaymentForm,"employment":EmploymentForm}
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
            if action=="employment":
                SupportEmploymentProfile.objects.update_or_create(member=member,defaults=d)
                member.title=d["job_title"]
                member.save(update_fields=["title","updated_at"])
            elif action=="shift":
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
    profile=SupportEmploymentProfile.objects.filter(member=member).first()
    initial={k:getattr(profile,k) for k in EmploymentForm.base_fields} if profile else {"job_title":member.title}
    ctx["employment_form"]=EmploymentForm(initial=initial)
    ctx["employment_profile"]=profile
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
