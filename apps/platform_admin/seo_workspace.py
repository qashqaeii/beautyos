"""First-party editorial and metadata inventory, not a search-engine ranking feed."""
from datetime import timedelta
from urllib.parse import urlencode
from django.urls import reverse
from apps.core.widgets import JalaliDateWidget
from apps.core.utils.dates import (parse_jalali_date, parse_jalali_month_param, gregorian_bounds_for_jalali_month, add_jalali_months, jalali_month_query_value, week_start_saturday, JALALI_MONTH_NAMES_FA)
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
    from apps.platform_admin.seo_dashboard import dashboard_context
    return render(request, "platform_admin/seo_dashboard.html", dashboard_context(request.GET))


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
    scheduled_on=JalaliDateField(label="تاریخ برنامه انتشار (شمسی)", widget=JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog"}))
    class Meta:
        model=EditorialPlan
        fields=("title","keyword","article","scheduled_on","status","brief","owner")
        labels={"title":"عنوان برنامه","keyword":"کلمه کلیدی","article":"مقاله موجود","status":"مرحله تحریریه","brief":"شرح محتوا","owner":"مسئول"}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["owner"].queryset=get_user_model().objects.filter(is_active=True,is_superuser=True)
        self.fields["brief"].widget.attrs["rows"] = 3
        for key in ("keyword", "article", "owner"):
            self.fields[key].empty_label = "انتخاب اختیاری"
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"
            field.error_messages["required"] = "تکمیل این فیلد الزامی است."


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
    today = timezone.localdate()
    now = timezone.now()
    window = request.GET.get("window", "")
    if window not in ("week", "overdue"):
        window = ""
    layout = request.GET.get("view", "list" if window == "overdue" else "week" if window == "week" else "month")
    if layout not in ("month", "week", "list", "board"):
        layout = "month"
    jy, jm = parse_jalali_month_param(request.GET.get("month"), today)
    start, end = gregorian_bounds_for_jalali_month(jy, jm)
    try:
        selected = parse_jalali_date(request.GET.get("day", ""))
        if not start <= selected <= end:
            selected = today if start <= today <= end else start
    except ValueError:
        selected = today if start <= today <= end else start
    choices = list(EditorialPlan._meta.get_field("status").choices) + [("published", "منتشرشده")]
    state = request.GET.get("status", "")
    if state not in dict(choices):
        state = ""
    q = request.GET.get("q", "").strip()[:100]
    params = dict(view=layout, month=jalali_month_query_value(jy,jm), day=to_jalali(selected), status=state, q=q, window=window)
    def link(**changes):
        return reverse("platform_admin:seo_plans") + "?" + urlencode({**params, **changes})
    item = get_object_or_404(EditorialPlan.objects.select_for_update(), pk=pk) if pk else None
    form = PlanForm(request.POST if request.method == "POST" else None, instance=item,
                    initial={"scheduled_on": selected} if item is None else None)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        sy, sm = parse_jalali_month_param(to_jalali(saved.scheduled_on), today)
        return redirect(link(month=jalali_month_query_value(sy, sm), day=to_jalali(saved.scheduled_on), window=""))
    qs = EditorialPlan.objects.select_related("article", "keyword", "owner")
    if window == "week":
        qs = qs.filter(scheduled_on__range=(today, today+timedelta(days=6)))
    elif window == "overdue":
        qs = qs.filter(scheduled_on__lt=today).exclude(published_plan_rule(now))
    if q:
        qs = qs.filter(Q(title__icontains=q)|Q(keyword__phrase__icontains=q))
    if state == "published":
        qs = qs.filter(published_plan_rule(now))
    elif state:
        qs = qs.filter(status=state).exclude(published_plan_rule(now))
    first = week_start_saturday(start) if layout == "month" else week_start_saturday(selected)
    last = week_start_saturday(end)+timedelta(days=6) if layout == "month" else first+timedelta(days=6)
    if layout in ("month", "week"):
        visible = qs.filter(scheduled_on__range=(first,last))
    elif layout == "board" and not window:
        visible = qs.filter(scheduled_on__range=(start,end))
    else:
        visible = qs
    def decorate(row):
        row.display_state = "published" if row.article and row.article.status == "published" and row.article.published_at and row.article.published_at <= now else row.status
        row.display_label = dict(choices)[row.display_state]
        row.overdue = row.scheduled_on < today and row.display_state != "published"
        row.edit_url = reverse("platform_admin:seo_plan_edit", args=[row.pk]) + "?" + urlencode(params)
        return row
    page = Paginator(visible,25).get_page(request.GET.get("page"))
    for row in page:
        decorate(row)
    cells, board = [], []
    if layout in ("month","week"):
        groups = {}
        for row in visible:
            groups.setdefault(row.scheduled_on, []).append(decorate(row))
        for offset in range((last-first).days+1):
            day = first+timedelta(days=offset)
            events = groups.get(day, [])
            cells.append(dict(day=day, number=int(to_jalali(day).split("/")[-1]), outside=not start<=day<=end,
                              today=day==today, selected=day==selected, events=events[:3], extra=max(0,len(events)-3),
                              url=link(day=to_jalali(day), month=jalali_month_query_value(*parse_jalali_month_param(to_jalali(day),today))),
                              new_url=link(day=to_jalali(day), month=jalali_month_query_value(*parse_jalali_month_param(to_jalali(day),today)), new=1)))
    elif layout == "board":
        for key,label in choices:
            group = visible.filter(published_plan_rule(now)) if key=="published" else visible.filter(status=key).exclude(published_plan_rule(now))
            board.append((key,label,group.count(),[decorate(row) for row in group[:25]]))
    if layout == "week":
        prev, nxt = selected-timedelta(days=7), selected+timedelta(days=7)
    else:
        prev = gregorian_bounds_for_jalali_month(*add_jalali_months(jy,jm,-1))[0]
        nxt = gregorian_bounds_for_jalali_month(*add_jalali_months(jy,jm,1))[0]
    def date_link(day):
        return link(day=to_jalali(day), month=jalali_month_query_value(*parse_jalali_month_param(to_jalali(day),today)), window="")
    return render(request,"platform_admin/seo_plans.html",{
        "form":form,"item":item,"today":today,"window":window,"now":now,"page":page,
        "layout":layout,"cells":cells,"board":board,"selected":selected,"selected_events":[decorate(row) for row in qs.filter(scheduled_on=selected)],
        "month_title":JALALI_MONTH_NAMES_FA[jm-1]+" "+str(jy),"month":params["month"],"day":params["day"],"state":state,"q":q,"choices":choices,
        "views":[(k,label,link(view=k)) for k,label in (("month","ماهانه"),("week","هفتگی"),("list","فهرست"),("board","کانبان"))],
        "prev_url":date_link(prev),"next_url":date_link(nxt),"today_url":date_link(today),
        "new_url":link(new=1),"return_url":link(),"query":urlencode(params),
        "show_form":bool(item or request.method=="POST" or request.GET.get("new")=="1"),
        "month_options":[(jalali_month_query_value(jy,m), label) for m,label in enumerate(JALALI_MONTH_NAMES_FA,1)],
        "year":jy,"month_number":jm,
    })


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
