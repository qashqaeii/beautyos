"""Read-only, overlapping audience groups based on observed platform facts."""
from datetime import timedelta
from django.db.models import Exists, OuterRef, Q, Subquery, Count
from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django import forms
from urllib.parse import urlencode
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import PlatformActivityEvent, PlatformSubscriptionOrder, SalonSubscription, MarketingCampaign
from apps.salons.models import Salon
from apps.platform_admin.models import SavedAudience, SubscriptionPlan

LABELS = {
    "new": "سالن‌های جدید (۳۰ روز)",
    "setup": "راه‌اندازی ناتمام",
    "trial": "آزمایشی معتبر",
    "unpaid_active": "فعالیت اخیر بدون خرید تأییدشده",
    "paid_active": "خریدار دارای اشتراک معتبر",
    "renewal": "اشتراک فعال نزدیک انقضا",
    "expired_buyer": "خریدار با اشتراک پایان‌یافته",
    "declining": "فعالیت دوره قبل بدون رویداد اخیر",
    "no_events": "بدون سابقه رویداد ثبت‌شده",
    "repeat": "دارای حداقل دو خرید تأییدشده",
}


def audience_queryset(now=None):
    now=now or timezone.now()
    recent=now-timedelta(days=30)
    earlier=recent-timedelta(days=30)
    events=PlatformActivityEvent.objects.filter(salon_id=OuterRef("pk"),occurred_at__lte=now)
    orders=PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("pk"),status="verified",verified_at__lte=now)
    subscriptions=SalonSubscription.objects.filter(salon_id=OuterRef("pk"))
    valid=subscriptions.filter(status="active",starts_at__lte=now,ends_at__gt=now)
    return Salon.objects.filter(is_active=True,created_at__lte=now).select_related(
        "settings","platform_subscription","registration_attribution__campaign").annotate(
        recent_event=Exists(events.filter(occurred_at__gte=recent)),
        prior_event=Exists(events.filter(occurred_at__gte=earlier,occurred_at__lt=recent)),
        any_event=Exists(events), paid=Exists(orders),
        repeat_paid=Exists(orders.order_by("pk")[1:2]),
        last_event_at=Subquery(events.order_by("-occurred_at","-pk").values("occurred_at")[:1]),
        valid_subscription=Exists(valid),
        near_expiry=Exists(valid.filter(ends_at__lte=now+timedelta(days=7))),
        trial_valid=Exists(subscriptions.filter(status="trial",starts_at__lte=now,ends_at__gt=now,trial_ends_at__gt=now)),
        ended=Exists(subscriptions.filter(ends_at__lte=now)),
    )


def segment_rules(now):
    return {
        "new": Q(created_at__gte=now-timedelta(days=30)),
        "setup": Q(settings__onboarding_completed_at__isnull=True),
        "trial": Q(trial_valid=True),
        "unpaid_active": Q(recent_event=True,paid=False),
        "paid_active": Q(paid=True,valid_subscription=True),
        "renewal": Q(near_expiry=True),
        "expired_buyer": Q(paid=True,ended=True),
        "declining": Q(prior_event=True,recent_event=False),
        "no_events": Q(any_event=False),
        "repeat": Q(repeat_paid=True),
    }



GROUPS = [
    ("Acquisition & Onboarding", "جذب و راه‌اندازی", "user-plus", ["new","setup"]),
    ("Conversion", "تبدیل به خریدار", "target", ["trial","unpaid_active"]),
    ("Retention & Loyalty", "حفظ و وفاداری", "heart-handshake", ["paid_active","renewal","repeat","expired_buyer"]),
    ("Reactivation", "بررسی فعالیت و بازگشت", "refresh-cw", ["declining","no_events"]),
]
ACTIONS = {
    "new":"معرفی امکانات و خوشامدگویی", "setup":"کمک به تکمیل راه‌اندازی",
    "trial":"بررسی تجربه دوره آزمایشی", "unpaid_active":"بررسی نیاز به اشتراک",
    "paid_active":"حفظ رضایت مشتری", "renewal":"بررسی نیاز به تمدید",
    "repeat":"بررسی فرصت وفاداری", "expired_buyer":"بررسی علت عدم تمدید",
    "declining":"بررسی کاهش فعالیت ثبت‌شده", "no_events":"بررسی کیفیت داده و راه‌اندازی",
}

class AudienceFilter(forms.Form):
    q=forms.CharField(required=False,max_length=120,label="جستجوی سالن یا شهر")
    city=forms.CharField(required=False,max_length=100,label="شهر")
    campaign=forms.ModelChoiceField(queryset=MarketingCampaign.objects.all(),required=False,label="کمپین")
    plan=forms.ModelChoiceField(queryset=SubscriptionPlan.objects.all(),required=False,label="پلن ثبت‌شده")
    age=forms.ChoiceField(required=False,choices=[("","همه"),("7","۷ روز اخیر"),("30","۳۰ روز اخیر"),("90","۹۰ روز اخیر")],label="زمان ایجاد سالن")
    setup=forms.ChoiceField(required=False,choices=[("","همه"),("yes","تکمیل"),("no","ناتمام")],label="راه‌اندازی")
    purchase=forms.ChoiceField(required=False,choices=[("","همه"),("yes","دارای خرید"),("no","بدون خرید"),("repeat","حداقل دو خرید")],label="خرید تأییدشده")
    activity=forms.ChoiceField(required=False,choices=[("","همه"),("recent","رویداد اخیر"),("declining","فقط دوره قبل"),("none","بدون سابقه رویداد")],label="فعالیت")
    subscription=forms.ChoiceField(required=False,choices=[("","همه"),("active","فعال و معتبر"),("trial","آزمایشی معتبر"),("ended","پایان اعتبار")],label="اعتبار اشتراک")
    source=forms.CharField(required=False,max_length=100,label="منبع جذب (شناسه دقیق)")
    segment=forms.ChoiceField(required=False,choices=[("","همه")]+list(LABELS.items()),label="گروه پایه")

    def criteria(self):
        return {key: str(value.pk if hasattr(value,"pk") else value)
                for key,value in self.cleaned_data.items() if value not in ("",None)}

def apply_filters(qs,data,now):
    if data.get("q"):
        qs=qs.filter(Q(name__icontains=data["q"])|Q(city__icontains=data["q"]))
    for key,lookup in (("city","city__iexact"),("campaign","registration_attribution__campaign_id"),
                       ("plan","platform_subscription__plan_id"),("source","registration_attribution__source")):
        if data.get(key):
            qs=qs.filter(**{lookup:data[key]})
    if data.get("age"):
        qs=qs.filter(created_at__gte=now-timedelta(days=int(data["age"])))
    for key,options in {
        "setup":{"yes":Q(settings__onboarding_completed_at__isnull=False),"no":Q(settings__onboarding_completed_at__isnull=True)},
        "purchase":{"yes":Q(paid=True),"no":Q(paid=False),"repeat":Q(repeat_paid=True)},
        "activity":{"recent":Q(recent_event=True),"declining":Q(prior_event=True,recent_event=False),"none":Q(any_event=False)},
        "subscription":{"active":Q(valid_subscription=True),"trial":Q(trial_valid=True),"ended":Q(ended=True)},
    }.items():
        if data.get(key) in options: qs=qs.filter(options[data[key]])
    return qs

@platform_required
@require_http_methods(["GET","POST"])
def dashboard(request):
    now=timezone.now()
    saved=SavedAudience.objects.order_by("name","pk")
    selected=None
    raw=request.GET.get("saved","")
    if raw.isascii() and raw.isdigit() and len(raw)<18:
        selected=get_object_or_404(saved,pk=int(raw))
    form=AudienceFilter(request.POST if request.method=="POST" else (selected.criteria if selected else request.GET))
    valid=form.is_valid()
    criteria=form.criteria() if valid else {}
    base=audience_queryset(now)
    rules=segment_rules(now)
    qs=apply_filters(base,criteria,now) if valid else base.none()
    counts=qs.aggregate(total=Count("pk"),**{key:Count("pk",filter=rule) for key,rule in rules.items()})
    segment=criteria.get("segment","")
    if segment: qs=qs.filter(rules[segment])
    name_error=""
    name=request.POST.get("name","").strip()
    if request.method=="POST" and request.POST.get("action")=="save":
        if not name or len(name)>120: name_error="نام گروه را حداکثر در ۱۲۰ نویسه وارد کنید."
        elif not criteria: name_error="حداقل یک شرط معتبر انتخاب کنید."
        elif valid:
            obj=SavedAudience.objects.create(name=name,criteria=criteria,created_by=request.user)
            return redirect(request.path+"?"+urlencode({"saved":obj.pk}))
    if request.method=="POST" and request.POST.get("action")=="delete" and selected:
        selected.delete()
        return redirect(request.path)
    query=urlencode(criteria)
    links=[]
    for title,label,icon,keys in GROUPS:
        items=[]
        for key in keys:
            params={**criteria,"segment":key}
            items.append(dict(key=key,label=LABELS[key],count=counts[key],share=round(100*counts[key]/counts["total"]) if counts["total"] else 0,
                action=ACTIONS[key],query=urlencode(params)))
        links.append(dict(title=title,label=label,icon=icon,items=items))
    return render(request,"platform_admin/audience_segments.html",{
        "groups":links,"total":counts["total"],"segment":segment,"form":form,"query":query,
        "all_query":urlencode({k:v for k,v in criteria.items() if k!="segment"}),
        "saved_audiences":saved,"selected":selected,"name":name,"name_error":name_error,
        "show_form":bool(request.GET.get("new") or request.method=="POST"),
        "page":Paginator(qs.order_by("-created_at","pk"),25).get_page(request.GET.get("page")),
    })
