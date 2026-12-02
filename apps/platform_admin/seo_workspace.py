"""First-party editorial and metadata inventory, not a search-engine ranking feed."""
from datetime import timedelta
from django import forms
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Length, Lower, Trim
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods
from apps.core.utils.dates import to_jalali
from apps.platform_admin.guards import platform_required
from apps.platform_admin.marketing_campaigns import JalaliDateField
from apps.platform_admin.models import SEOKeyword, EditorialPlan
from apps.website.models import BlogPost


def published_plan_rule(now):
    return Q(article__status="published", article__published_at__lte=now)


def audit_queryset():
    return BlogPost.published_qs().annotate(summary_length=Length(Trim("summary")), title_length=Length(Trim("title")))


ISSUES = {
    "summary": ("خلاصه یا توضیح متا ندارد", Q(summary_length=0)),
    "cover": ("تصویر شاخص ندارد", Q(cover_image="") | Q(cover_image__isnull=True)),
    "category": ("دسته‌بندی ندارد", Q(category="")),
    "long_title": ("عنوان نیازمند بررسی طول", Q(title_length__gt=70)),
}


@platform_required
@require_GET
def dashboard(request):
    today=timezone.localdate()
    now=timezone.now()
    plans=EditorialPlan.objects.exclude(published_plan_rule(now))
    return render(request,"platform_admin/seo_dashboard.html",{
        "published":BlogPost.published_qs().count(),"drafts":BlogPost.objects.filter(status="draft").count(),
        "overdue":plans.filter(scheduled_on__lt=today).count(),
        "upcoming":plans.filter(scheduled_on__range=(today,today+timedelta(days=7))).count(),
        "ideas":SEOKeyword.objects.filter(status="idea").count(),
        "issues":[{"key":key,"label":label,"count":audit_queryset().filter(rule).count()} for key,(label,rule) in ISSUES.items()],
        "recent":plans.select_related("keyword","article")[:10],
    })


class KeywordForm(forms.ModelForm):
    class Meta:
        model=SEOKeyword
        fields=("phrase","cluster","intent","priority","status","article","note")
        labels={"phrase":"عبارت کلیدی","cluster":"خوشه","intent":"هدف جستجو","priority":"اولویت ۱ تا ۵","status":"وضعیت","article":"مقاله مرتبط","note":"یادداشت"}
    def clean_phrase(self):
        phrase=" ".join(self.cleaned_data["phrase"].split())
        if SEOKeyword.objects.filter(phrase__iexact=phrase).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("این عبارت قبلاً ثبت شده است.")
        return phrase
    def clean(self):
        data=super().clean()
        if not 1<=(data.get("priority") or 0)<=5:
            self.add_error("priority","اولویت بین ۱ و ۵ است.")
        if data.get("status")=="covered" and not data.get("article"):
            self.add_error("article","مقاله مرتبط الزامی است.")
        return data


class PlanForm(forms.ModelForm):
    scheduled_on=JalaliDateField(label="تاریخ برنامه انتشار (شمسی)")
    class Meta:
        model=EditorialPlan
        fields=("title","keyword","article","scheduled_on","status","brief","owner")
        labels={"title":"عنوان برنامه","keyword":"کلمه کلیدی","article":"مقاله موجود","status":"مرحله تحریریه","brief":"شرح محتوا","owner":"مسئول"}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["owner"].queryset=get_user_model().objects.filter(is_active=True,is_superuser=True)
        if self.initial.get("scheduled_on"):
            self.initial["scheduled_on"]=to_jalali(self.initial["scheduled_on"])


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def keywords(request,pk=None):
    item=get_object_or_404(SEOKeyword.objects.select_for_update(),pk=pk) if pk else None
    form=KeywordForm(request.POST if request.method=="POST" else None,instance=item)
    if request.method=="POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:seo_keywords")
    qs=SEOKeyword.objects.select_related("article")
    status=request.GET.get("status","")
    if status in dict(SEOKeyword._meta.get_field("status").choices):
        qs=qs.filter(status=status)
    else:
        status=""
    q=request.GET.get("q","").strip()[:100]
    if q:
        qs=qs.filter(Q(phrase__icontains=q)|Q(cluster__icontains=q))
    return render(request,"platform_admin/seo_keywords.html",{"form":form,"item":item,"q":q,"status":status,
        "page":Paginator(qs,25).get_page(request.GET.get("page"))})


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def plans(request,pk=None):
    item=get_object_or_404(EditorialPlan.objects.select_for_update(),pk=pk) if pk else None
    form=PlanForm(request.POST if request.method=="POST" else None,instance=item)
    if request.method=="POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:seo_plans")
    today=timezone.localdate()
    qs=EditorialPlan.objects.select_related("article","keyword","owner")
    window=request.GET.get("window","")
    if window=="week":
        qs=qs.filter(scheduled_on__range=(today,today+timedelta(days=6)))
    elif window=="overdue":
        qs=qs.filter(scheduled_on__lt=today).exclude(published_plan_rule(timezone.now()))
    else:
        window=""
    return render(request,"platform_admin/seo_plans.html",{"form":form,"item":item,"today":today,"window":window,"now":timezone.now(),
        "page":Paginator(qs,25).get_page(request.GET.get("page"))})


@platform_required
@require_GET
def audit(request):
    qs=audit_queryset()
    issue=request.GET.get("issue","")
    if issue in ISSUES:
        qs=qs.filter(ISSUES[issue][1])
    else:
        issue=""
    return render(request,"platform_admin/seo_audit.html",{"issues":[{"key":key,"label":label,"count":audit_queryset().filter(rule).count()} for key,(label,rule) in ISSUES.items()],
        "issue":issue,"page":Paginator(qs,25).get_page(request.GET.get("page"))})
