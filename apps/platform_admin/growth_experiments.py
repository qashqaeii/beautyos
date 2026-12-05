"""Predeclared experiment plans and manually evidenced binary outcomes."""
from math import sqrt, erfc
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, F, ExpressionWrapper, IntegerField
from apps.core.widgets import JalaliDateWidget
from apps.core.utils.dates import to_jalali
from urllib.parse import urlencode
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.marketing_campaigns import JalaliDateField
from apps.platform_admin.models import GrowthExperiment


def analyze(exp):
    a, b, x, y = exp.control_n, exp.variant_n, exp.control_success, exp.variant_success
    pa, pb = x/a if a else None, y/b if b else None
    result = {"control_rate": None if pa is None else round(pa*100,2),
              "variant_rate": None if pb is None else round(pb*100,2),
              "difference": None, "relative_lift": None, "p_value": None, "conclusion": "insufficient"}
    if pa is None or pb is None:
        return result
    result["difference"] = round((pb-pa)*100,2)
    result["relative_lift"] = round((pb-pa)/pa*100,2) if pa else None
    if exp.status != "closed" or min(a,b) < exp.min_per_arm:
        return result
    pooled = (x+y)/(a+b)
    if min(a*pooled,a*(1-pooled),b*pooled,b*(1-pooled)) < 5:
        return result
    se = sqrt(pooled*(1-pooled)*(1/a+1/b))
    p = erfc(abs(pb-pa)/se/sqrt(2))
    result["p_value"] = round(p,6)
    result["conclusion"] = ("variant" if pb>pa else "control") if p<0.05 else "inconclusive"
    return result


class PlanForm(forms.ModelForm):
    starts_on=JalaliDateField(label="شروع شمسی", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))
    ends_on=JalaliDateField(label="پایان شمسی", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))
    class Meta:
        model=GrowthExperiment
        fields=("name","hypothesis","metric","control_label","variant_label","starts_on","ends_on","min_per_arm","impact","confidence","ease")
        labels={"name":"عنوان","hypothesis":"فرضیه","metric":"شاخص موفقیت دودویی","control_label":"گروه کنترل","variant_label":"نسخه آزمایشی","min_per_arm":"حداقل نمونه در هر گروه"}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for key in ("impact","confidence","ease"):
            self.fields[key].min_value=1
            self.fields[key].max_value=10
            self.fields[key].widget.attrs.update(min=1,max=10)
        self.fields["hypothesis"].widget.attrs["rows"]=3
        for field in self.fields.values():
            field.widget.attrs["class"]="input-field"
            field.error_messages.update(required="تکمیل این فیلد الزامی است.",invalid="مقدار معتبر نیست.")
    def clean(self):
        data=super().clean()
        for key in ("impact","confidence","ease"):
            if data.get(key) is not None and not 1<=data[key]<=10:
                self.add_error(key,"امتیاز باید بین ۱ و ۱۰ باشد.")

        if data.get("starts_on") and data.get("ends_on") and data["ends_on"]<data["starts_on"]:
            self.add_error("ends_on","پایان قبل از شروع است.")
        if not (data.get("min_per_arm") or 0)>=1:
            self.add_error("min_per_arm","حداقل یک نمونه لازم است.")
        return data


class OutcomeForm(forms.ModelForm):
    class Meta:
        model=GrowthExperiment
        fields=("control_n","control_success","variant_n","variant_success","evidence")
        labels={"control_n":"نمونه کنترل","control_success":"موفقیت کنترل","variant_n":"نمونه آزمایش","variant_success":"موفقیت آزمایش","evidence":"منبع داده و روش تخصیص گروه‌ها"}
    def clean(self):
        data=super().clean()
        for arm in ("control","variant"):
            n=data.get(arm+"_n")
            successes=data.get(arm+"_success")
            if n is not None and successes is not None and successes>n:
                self.add_error(arm+"_success","موفقیت نمی‌تواند بیشتر از نمونه باشد.")
        if not data.get("evidence","").strip():
            self.add_error("evidence","منبع و روش جمع‌آوری داده الزامی است.")
        return data


@platform_required
@require_http_methods(["GET","POST"])
def desk(request):
    today=timezone.localdate()
    base=GrowthExperiment.objects.all()
    edit=request.GET.get("edit","")
    instance=get_object_or_404(base,status="draft",pk=int(edit)) if edit.isascii() and edit.isdigit() and len(edit)<18 else None
    form=PlanForm(request.POST if request.method=="POST" else None,instance=instance)
    if instance and request.method=="GET":
        for key in ("starts_on","ends_on"):
            form.initial[key]=to_jalali(getattr(instance,key)).strftime("%Y/%m/%d")
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            if instance:
                get_object_or_404(base.select_for_update(),pk=instance.pk,status="draft")
            exp=form.save(commit=False)
            exp.updated_by=request.user
            exp.save()
        return redirect("platform_admin:growth_experiment_detail",pk=exp.pk)
    summary={"total":base.count(),"running":base.filter(status="running",ends_on__gte=today).count(),
        "draft":base.filter(status="draft").count(),"ready":base.filter(status="running",ends_on__lt=today).count(),
        "closed":base.filter(status="closed").count(),"overdue":base.filter(status="draft",ends_on__lt=today).count()}
    qs=base.annotate(ice=ExpressionWrapper(F("impact")*F("confidence")*F("ease"),output_field=IntegerField()))
    scope=request.GET.get("scope","")
    rules={"running":Q(status="running",ends_on__gte=today),"draft":Q(status="draft"),
           "ready":Q(status="running",ends_on__lt=today),"closed":Q(status="closed"),"overdue":Q(status="draft",ends_on__lt=today)}
    if scope in rules: qs=qs.filter(rules[scope])
    else: scope=""
    q=request.GET.get("q","").strip()[:120]
    if q: qs=qs.filter(Q(name__icontains=q)|Q(metric__icontains=q)|Q(hypothesis__icontains=q))
    sort="ice" if request.GET.get("sort")=="ice" else "new"
    layout="grid" if request.GET.get("layout")=="grid" else "table"
    query=urlencode(dict(q=q,scope=scope,sort=sort,layout=layout))
    page=Paginator(qs.order_by("-ice","-pk") if sort=="ice" else qs.order_by("-created_at","-pk"),25).get_page(request.GET.get("page"))
    for item in page:
        item.analysis=analyze(item)
        item.sample_progress=min(100,int(100*min(item.control_n,item.variant_n)/item.min_per_arm))
    kpis=[("Total Experiments","کل آزمایش‌ها","flask-conical",summary["total"],""),
          ("Running Experiments","در حال اجرا","play-circle",summary["running"],"running"),
          ("Experiment Backlog","پیش‌نویس‌ها","layers",summary["draft"],"draft"),
          ("Ready for Analysis","پایان بازه اجرا","chart-no-axes-combined",summary["ready"],"ready"),
          ("Closed Experiments","پایان‌یافته","check-circle",summary["closed"],"closed"),
          ("Expired Plans","طرح منقضی","calendar-clock",summary["overdue"],"overdue")]
    return render(request,"platform_admin/growth_experiments.html",dict(form=form,page=page,summary=summary,kpis=kpis,
        q=q,scope=scope,sort=sort,layout=layout,query=query,instance=instance,show_form=bool(instance or request.GET.get("new") or request.method=="POST")))


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def detail(request,pk):
    exp=get_object_or_404(GrowthExperiment.objects.select_for_update(),pk=pk)
    error=""
    form=OutcomeForm(instance=exp)
    today=timezone.localdate()
    if request.method=="POST":
        action=request.POST.get("action")
        if action=="start" and exp.status=="draft" and exp.starts_on<=today<=exp.ends_on:
            exp.status="running"
            exp.updated_by=request.user
            exp.save(update_fields=["status","updated_by","updated_at"])
            return redirect("platform_admin:growth_experiment_detail",pk=pk)
        if action=="progress" and exp.status=="running":
            form=OutcomeForm(request.POST,instance=exp)
            if form.is_valid():
                exp=form.save(commit=False)
                exp.updated_by=request.user
                exp.save()
                return redirect("platform_admin:growth_experiment_detail",pk=pk)
        if action=="learnings" and exp.status=="closed":
            exp.learnings=request.POST.get("learnings","").strip()[:2000]
            exp.decision=request.POST.get("decision","").strip()[:500]
            exp.updated_by=request.user
            exp.save(update_fields=["learnings","decision","updated_by","updated_at"])
            return redirect("platform_admin:growth_experiment_detail",pk=pk)
        if action=="close" and exp.status=="running" and today>=exp.ends_on:
            form=OutcomeForm(request.POST,instance=exp)
            if form.is_valid():
                exp=form.save(commit=False)
                exp.status="closed"
                exp.updated_by=request.user
                exp.save()
                return redirect("platform_admin:growth_experiment_detail",pk=pk)
        else:
            error="عملیات با وضعیت یا تاریخ آزمایش سازگار نیست."
    return render(request,"platform_admin/growth_experiment_detail.html",{
        "experiment":exp,"form":form,"result":analyze(exp),"error":error,"today":today})
