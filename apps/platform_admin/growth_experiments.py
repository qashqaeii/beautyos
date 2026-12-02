"""Predeclared experiment plans and manually evidenced binary outcomes."""
from math import sqrt, erfc
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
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
              "difference": None, "p_value": None, "conclusion": "insufficient"}
    if pa is None or pb is None:
        return result
    result["difference"] = round((pb-pa)*100,2)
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
    starts_on=JalaliDateField(label="شروع شمسی")
    ends_on=JalaliDateField(label="پایان شمسی")
    class Meta:
        model=GrowthExperiment
        fields=("name","hypothesis","metric","control_label","variant_label","starts_on","ends_on","min_per_arm")
        labels={"name":"عنوان","hypothesis":"فرضیه","metric":"شاخص موفقیت دودویی","control_label":"گروه کنترل","variant_label":"نسخه آزمایشی","min_per_arm":"حداقل نمونه در هر گروه"}
    def clean(self):
        data=super().clean()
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
    form=PlanForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        exp=form.save(commit=False)
        exp.updated_by=request.user
        exp.save()
        return redirect("platform_admin:growth_experiment_detail",pk=exp.pk)
    return render(request,"platform_admin/growth_experiments.html",{
        "form":form,"page":Paginator(GrowthExperiment.objects.all(),25).get_page(request.GET.get("page"))})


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
        "experiment":exp,"form":form,"result":analyze(exp),"error":error})
