"""Source-labelled imports, public landing inventory and non-causal content attribution."""
from datetime import timedelta
from django import forms
from django.db import transaction
from django.db.models import Sum, Count, Exists, OuterRef, Q
from django.core.paginator import Paginator
from django.shortcuts import render,redirect,get_object_or_404
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET,require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.marketing_campaigns import JalaliDateField
from apps.platform_admin.models import ContentLanding,SEOCompetitor,SEOReportRow,RegistrationAttribution,PlatformSubscriptionOrder
from apps.website.models import BlogPost
from apps.platform_admin.google_reporting import TOTAL, property_for, status, sync
from django.contrib import messages


class LandingForm(forms.ModelForm):
    class Meta:
        model=ContentLanding
        fields=("title","slug","description","body","campaign","is_published")
        labels={"title":"عنوان","slug":"نشانی","description":"توضیح متا","body":"متن صفحه","campaign":"کمپین مرتبط","is_published":"انتشار عمومی"}
    def clean_slug(self):
        slug=self.cleaned_data["slug"]
        if self.instance.pk and self.instance.slug!=slug:
            raise forms.ValidationError("نشانی پس از ثبت ثابت است.")
        return slug


class CompetitorForm(forms.ModelForm):
    observed_on=JalaliDateField(label="تاریخ مشاهده")
    class Meta:
        model=SEOCompetitor
        fields=("name","url","observed_on","evidence","strengths","gaps")
        labels={"name":"رقیب","url":"نشانی","evidence":"شواهد مشاهده‌شده","strengths":"مزیت‌ها","gaps":"فرصت‌ها"}
    def clean_observed_on(self):
        value=self.cleaned_data["observed_on"]
        if value>timezone.localdate():
            raise forms.ValidationError("تاریخ آینده معتبر نیست.")
        return value


class MetricForm(forms.Form):
    property_key=forms.CharField(max_length=200,label="شناسه Property")
    day=JalaliDateField(label="تاریخ شمسی گزارش")
    path=forms.CharField(max_length=500,label="نشانی صفحه یا مسیر")
    visits=forms.IntegerField(min_value=0,max_value=10**12,label="کلیک GSC یا نشست GA4")
    impressions=forms.IntegerField(required=False,min_value=0,max_value=10**12,label="نمایش GSC")
    position=forms.DecimalField(required=False,min_value=1,max_digits=10,decimal_places=3,label="میانگین رتبه GSC")
    conversions=forms.IntegerField(required=False,min_value=0,max_value=10**12,label="تبدیل GA4")
    evidence=forms.CharField(max_length=300,label="مرجع فایل خروجی یا گزارش اصلی")
    def __init__(self,*args,source,**kwargs):
        super().__init__(*args,**kwargs)
        self.source=source
        if source == 'gsc':
            self.fields.pop('conversions')
            self.fields['visits'].label='کلیک گوگل'
        else:
            self.fields.pop('impressions')
            self.fields.pop('position')
            self.fields['visits'].label='نشست‌ها'
        self.fields['property_key'].label='شناسه سایت در گوگل'
    def clean(self):
        data=super().clean()
        if data.get("day") and data["day"]>timezone.localdate():
            self.add_error("day","تاریخ آینده معتبر نیست.")
        if self.source=="gsc":
            if data.get("impressions") is None or data.get("visits",0)>data["impressions"]:
                self.add_error("impressions","نمایش معتبر و حداقل برابر کلیک لازم است.")
            if data.get("conversions") is not None:
                self.add_error("conversions","تبدیل در این گزارش ثبت نمی‌شود.")
        elif data.get("impressions") is not None or data.get("position") is not None:
            self.add_error(None,"نمایش و رتبه فقط برای GSC است.")
        return data


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def landings(request,pk=None):
    item=get_object_or_404(ContentLanding.objects.select_for_update(),pk=pk) if pk else None
    form=LandingForm(request.POST if request.method=="POST" else None,instance=item)
    if request.method=="POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:seo_landings")
    return render(request,"platform_admin/seo_extended.html",{"title":"صفحات فرود","kind":"landing","form":form,
        "page":Paginator(ContentLanding.objects.order_by("-pk"),25).get_page(request.GET.get("page"))})


@platform_required
@require_http_methods(["GET","POST"])
def competitors(request):
    form=CompetitorForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:seo_competitors")
    return render(request,"platform_admin/seo_extended.html",{"title":"تحلیل رقبا","kind":"competitor","form":form,
        "page":Paginator(SEOCompetitor.objects.all(),25).get_page(request.GET.get("page"))})


@platform_required
@require_http_methods(["GET","POST"])
def metrics(request,source):
    if source not in ("gsc","ga4"):
        raise Http404
    if request.method == "POST" and request.POST.get("action") == "sync":
        try:
            count = sync(source, 1)
            messages.success(request, f"همگام‌سازی انجام شد؛ {count} ردیف دریافت شد.")
        except Exception:
            messages.error(request, "دریافت گزارش ناموفق بود؛ تنظیمات و دسترسی گوگل را بررسی کنید.")
        return redirect("platform_admin:seo_metrics", source=source)
    form=MetricForm(request.POST if request.method=="POST" else None,source=source, initial={"property_key": property_for(source)})
    if request.method=="POST" and form.is_valid():
        data=dict(form.cleaned_data)
        keys={k:data.pop(k) for k in ("property_key","day","path")}
        if keys["path"] == TOTAL or SEOReportRow.objects.filter(source=source, **keys, evidence="Google API · automatic").exists():
            form.add_error("path", "گزارش خودکار قابل جایگزینی دستی نیست.")
        else:
            SEOReportRow.objects.update_or_create(source=source,**keys,defaults=data)
            return redirect("platform_admin:seo_metrics",source=source)
    qs=SEOReportRow.objects.filter(source=source)
    property_key=property_for(source) or request.GET.get("property","")[:200]
    if property_key:
        qs=qs.filter(property_key=property_key)
    # Avoid pooling overlapping properties and differently scoped data.
    return render(request,"platform_admin/google_metrics.html",{"title":"سرچ کنسول" if source=="gsc" else "گوگل آنالیتیکس",
        "kind":"metric","source":source,"form":form,"page":Paginator(qs,25).get_page(request.GET.get("page")),
        "property_key":property_key, "connection":status(source), "show_form":request.method=="POST" or request.GET.get("new")=="1"})


@platform_required
@require_GET
def conversions(request):
    now=timezone.now()
    rows=[]
    for page in ContentLanding.objects.exclude(campaign__isnull=True).select_related("campaign").order_by("pk")[:100]:
        cohort=RegistrationAttribution.objects.filter(campaign_id=page.campaign_id,created_at__lte=now)
        bought=PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("salon_id"),status="verified",
            verified_at__gte=OuterRef("created_at"),verified_at__lte=now)
        rows.append({"landing":page,"registered":cohort.count(),"buyers":cohort.filter(Exists(bought)).count()})
    return render(request,"platform_admin/seo_extended.html",{"title":"تبدیل محتوا","kind":"conversion","rows":rows})


@platform_required
@require_GET
def technical(request):
    from apps.website.sitemaps import SITEMAPS
    routes=("home","features","blog","faq","contact","privacy","terms","sitemap","robots")
    return render(request,"platform_admin/seo_extended.html",{"title":"سلامت فنی سئو","kind":"technical",
        "routes":[reverse("website:"+name) for name in routes],"sections":list(SITEMAPS),
        "public_articles":BlogPost.published_qs().count(),"public_landings":ContentLanding.objects.filter(is_published=True).count()})
