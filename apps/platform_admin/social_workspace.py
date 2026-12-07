"""Internal social publishing plans and operator-sourced evidence; no external publishing."""
from datetime import timedelta
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods
from apps.core.utils.dates import to_jalali
from apps.platform_admin.guards import platform_required
from apps.platform_admin.marketing_campaigns import JalaliDateField
from apps.platform_admin.models import (
    SocialAccount, SocialIdea, SocialPostPlan, SocialSnapshot, SocialPartner,
    RegistrationAttribution, PlatformSubscriptionOrder,
)


class AccountForm(forms.ModelForm):
    class Meta:
        model=SocialAccount
        fields=("network","handle","profile_url","is_active")
        labels={"network":"شبکه","handle":"نام حساب","profile_url":"نشانی عمومی","is_active":"فعال"}
    def clean_handle(self):
        return self.cleaned_data["handle"].strip().lstrip("@").lower()


class IdeaForm(forms.ModelForm):
    class Meta:
        model=SocialIdea
        fields=("title","pillar","brief","status")
        labels={"title":"عنوان ایده","pillar":"ستون محتوایی","brief":"شرح","status":"وضعیت"}


class PostForm(forms.ModelForm):
    scheduled_on=JalaliDateField(label="تاریخ برنامه (شمسی)")
    class Meta:
        model=SocialPostPlan
        fields=("account","idea","campaign","title","caption","format","scheduled_on","status","published_url")
        labels={"account":"حساب","idea":"ایده","campaign":"کمپین","title":"عنوان","caption":"کپشن","format":"نوع","status":"وضعیت","published_url":"نشانی انتشار واقعی"}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if self.initial.get("scheduled_on"):
            self.initial["scheduled_on"]=to_jalali(self.initial["scheduled_on"])
    def clean(self):
        data=super().clean()
        account=data.get("account")
        fmt=data.get("format")
        if account and fmt and ((account.network=="telegram" and fmt!="message") or (account.network=="instagram" and fmt=="message")):
            self.add_error("format","نوع محتوا با شبکه سازگار نیست.")
        if data.get("status")=="published" and not data.get("published_url"):
            self.add_error("published_url","نشانی انتشار واقعی الزامی است.")
        return data


class SnapshotForm(forms.ModelForm):
    day=JalaliDateField(label="تاریخ مشاهده شمسی")
    class Meta:
        model=SocialSnapshot
        fields=("post","day","impressions","reach","interactions","clicks","evidence")
        labels={"post":"محتوا","impressions":"نمایش تجمعی","reach":"دسترسی تجمعی","interactions":"تعامل تجمعی","clicks":"کلیک تجمعی","evidence":"مرجع گزارش اصلی"}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["post"].queryset=SocialPostPlan.objects.filter(status="published")
        if self.initial.get("day"):
            self.initial["day"]=to_jalali(self.initial["day"])
    def clean(self):
        data=super().clean()
        if data.get("day") and data["day"]>timezone.localdate():
            self.add_error("day","تاریخ آینده معتبر نیست.")
        if all(data.get(k) is None for k in ("impressions","reach","interactions","clicks")):
            self.add_error(None,"حداقل یک شاخص ثبت کنید.")
        return data


class PartnerForm(forms.ModelForm):
    class Meta:
        model=SocialPartner
        fields=("name","profile_url","campaign","status","proposed_cost","note")
        labels={"name":"نام همکار","profile_url":"نشانی عمومی","campaign":"کمپین","status":"وضعیت","proposed_cost":"هزینه پیشنهادی تومان","note":"شرح همکاری"}


SECTIONS={
    "accounts":(SocialAccount,AccountForm,"حساب‌های اجتماعی"),
    "ideas":(SocialIdea,IdeaForm,"بانک ایده"),
    "calendar":(SocialPostPlan,PostForm,"تقویم انتشار"),
    "engagement":(SocialSnapshot,SnapshotForm,"گزارش تعامل"),
    "partners":(SocialPartner,PartnerForm,"همکاری با اینفلوئنسرها"),
}


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def desk(request,section,pk=None):
    if section not in SECTIONS:
        raise Http404
    model,form_class,title=SECTIONS[section]
    obj=get_object_or_404(model.objects.select_for_update(),pk=pk) if pk else None
    form=form_class(request.POST if request.method=="POST" else None,instance=obj)
    if request.method=="POST" and form.is_valid():
        item=form.save(commit=False)
        if section=="calendar":
            item.published_at=(item.published_at or timezone.now()) if item.status=="published" else None
        item.save()
        return redirect("platform_admin:social_desk",section=section)
    qs=model.objects.all()
    if section=="calendar":
        qs=qs.select_related("account","campaign","idea")
    elif section=="engagement":
        qs=qs.select_related("post","post__account")
    page = Paginator(qs,25).get_page(request.GET.get("page"))
    return_url = reverse("platform_admin:social_desk", kwargs={"section": section})
    if page.number > 1:
        return_url += "?page=" + str(page.number)
    for field in form.fields.values():
        if not isinstance(field.widget, forms.CheckboxInput):
            field.widget.attrs["class"] = (field.widget.attrs.get("class", "") + " input-field").strip()
        if isinstance(field.widget, forms.Textarea):
            field.widget.attrs["rows"] = 3
        if isinstance(field, forms.ModelChoiceField):
            field.empty_label = "انتخاب کنید"
    return render(request,"platform_admin/social_desk.html",{"section":section,"title":title,"form":form,
        "page":page,"item":obj,"show_form":bool(pk or request.method=="POST" or request.GET.get("new")=="1"),
        "return_url":return_url,"new_url":return_url + ("&" if "?" in return_url else "?") + "new=1"})


@platform_required
@require_GET
def dashboard(request):
    today=timezone.localdate()
    now=timezone.now()
    network=request.GET.get("network","")
    accounts=SocialAccount.objects.all()
    if network in ("instagram","telegram"):
        accounts=accounts.filter(network=network)
    else:
        network=""
    posts=SocialPostPlan.objects.filter(account__in=accounts)
    upcoming=posts.filter(scheduled_on__range=(today,today+timedelta(days=6)),status__in=["draft","ready"])
    overdue=posts.filter(scheduled_on__lt=today,status__in=["draft","ready"])
    latest=SocialSnapshot.objects.filter(post__in=posts,post__status="published").select_related("post","post__account")
    # Each post is shown once with its newest observation. Never sum cumulative snapshots.
    latest=latest.filter(pk=SocialSnapshot.objects.filter(post_id=OuterRef("post_id")).order_by("-day","-pk").values("pk")[:1])
    rows=[]
    for snapshot in latest[:30]:
        rows.append({"snapshot":snapshot,"rate":round(100*snapshot.interactions/snapshot.reach,2) if snapshot.reach and snapshot.interactions is not None else None})
    campaigns=posts.exclude(campaign__isnull=True).values_list("campaign_id",flat=True).distinct()
    from apps.platform_admin.models import MarketingCampaign
    conversions=[]
    for campaign in MarketingCampaign.objects.filter(pk__in=campaigns).order_by("pk")[:100]:
        cohort=RegistrationAttribution.objects.filter(campaign=campaign,created_at__lte=now)
        bought=PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("salon_id"),status="verified",verified_at__gte=OuterRef("created_at"),verified_at__lte=now)
        conversions.append({"campaign":campaign,"registered":cohort.count(),"buyers":cohort.filter(Exists(bought)).count()})
    return render(request,"platform_admin/social_dashboard.html",{
        "network":network,"accounts":accounts[:30],"account_count":accounts.count(),"published":posts.filter(status="published").count(),
        "upcoming_count":upcoming.count(),"overdue":overdue.count(),"upcoming":upcoming.select_related("account")[:30],
        "ideas":SocialIdea.objects.filter(status="idea").count(),"engagement":rows,"partners":SocialPartner.objects.count(),"conversions":conversions})
