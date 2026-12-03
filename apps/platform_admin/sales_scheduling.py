"""Sales scheduling on the existing next-followup field, with audited updates."""
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
import jdatetime

from apps.core.utils.dates import (
    JALALI_MONTH_NAMES_FA, add_jalali_months, gregorian_bounds_for_jalali_month,
    jalali_month_bounds, jalali_range_label, to_jalali, week_start_saturday,
)
from apps.platform_admin.marketing_campaigns import JalaliDateField
from apps.platform_admin.models import SalesLead, SalesActivity


def open_leads():
    return SalesLead.objects.exclude(stage__in=("won","lost"))


class ScheduleForm(forms.Form):
    lead = forms.ModelChoiceField(queryset=SalesLead.objects.none(), label="سرنخ")
    day = JalaliDateField(label="تاریخ شمسی", widget=forms.TextInput(attrs={"placeholder":"۱۴۰۵/۰۹/۱۲"}))
    time = forms.TimeField(label="ساعت", widget=forms.TimeInput(format="%H:%M",attrs={"type":"time"}))
    note = forms.CharField(label="هدف پیگیری", required=False,max_length=500,widget=forms.Textarea(attrs={"rows":2}))
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["lead"].queryset=open_leads().order_by("name","pk")
        for field in self.fields.values():
            field.widget.attrs["class"]="input-field"
    def clean_day(self):
        day=self.cleaned_data["day"]
        if not 1900<=day.year<=2100:
            raise forms.ValidationError("تاریخ خارج از محدوده است.")
        return day


def calendar_workspace(request):
    now=timezone.now()
    today=timezone.localdate(now)
    raw=request.GET.get("date",request.GET.get("week",today.isoformat()))
    try:
        if request.GET.get("jalali_date"):
            selected=JalaliDateField().clean(request.GET["jalali_date"])
        else:
            selected=date.fromisoformat(raw)
        if not 1900<=selected.year<=2100:
            raise ValueError
    except (ValueError,TypeError,forms.ValidationError):
        selected=today
    view=request.GET.get("view","week")
    if view not in ("day","week","month"):
        view="week"
    responsible=request.GET.get("responsible","")
    if responsible not in ("","me","unassigned"):
        responsible=""
    active=open_leads()
    if responsible=="me":
        active=active.filter(owner=request.user)
    elif responsible=="unassigned":
        active=active.filter(owner__isnull=True)
    def url(day=selected,mode=view,**extra):
        return reverse("platform_admin:sales_calendar")+"?"+urlencode(
            {"date":day.isoformat(),"view":mode,"responsible":responsible,**extra})
    form=ScheduleForm(request.POST if request.method=="POST" else None,
        initial={"day":to_jalali(selected),"time":"10:00"})
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            lead=open_leads().select_for_update().filter(pk=form.cleaned_data["lead"].pk).first()
            if lead is None:
                form.add_error("lead","این پرونده دیگر باز نیست.")
            else:
                before=lead.next_followup
                lead.next_followup=timezone.make_aware(datetime.combine(form.cleaned_data["day"],form.cleaned_data["time"]))
                lead.save(update_fields=["next_followup","updated_at"])
                SalesActivity.objects.create(lead=lead,author=request.user,kind="note",
                    note="زمان‌بندی پیگیری: "+str(before or "—")+" ← "+str(lead.next_followup)+"؛ "+form.cleaned_data["note"])
                messages.success(request,"زمان پیگیری ذخیره شد.")
                return redirect(url(form.cleaned_data["day"]))
    week=week_start_saturday(selected)
    month_start,month_end=jalali_month_bounds(selected)
    jy,jm=jdatetime.date.fromgregorian(date=selected).year,jdatetime.date.fromgregorian(date=selected).month
    if view=="month":
        start=week_start_saturday(month_start)
        end=week_start_saturday(month_end)+timedelta(days=7)
        previous=gregorian_bounds_for_jalali_month(*add_jalali_months(jy,jm,-1))[0]
        following=gregorian_bounds_for_jalali_month(*add_jalali_months(jy,jm,1))[0]
    elif view=="day":
        start,end=selected,selected+timedelta(days=1)
        previous,following=selected-timedelta(days=1),selected+timedelta(days=1)
    else:
        start,end=week,week+timedelta(days=7)
        previous,following=selected-timedelta(days=7),selected+timedelta(days=7)
    days=[{"date":start+timedelta(days=i),"leads":[]} for i in range((end-start).days)]
    for day in days:
        d=day["date"]
        day.update(number=jdatetime.date.fromgregorian(date=d).day,jalali=to_jalali(d),
            outside=view=="month" and not month_start<=d<=month_end,
            day_url=url(d,"day"))
    events=active.filter(next_followup__date__gte=start,next_followup__date__lt=end).select_related("owner").order_by("next_followup","pk")
    for lead in events:
        index=(timezone.localtime(lead.next_followup).date()-start).days
        lead.is_overdue=lead.next_followup<now
        days[index]["leads"].append(lead)
    overdue=active.filter(next_followup__lt=now).select_related("owner").order_by("next_followup","pk")
    this_week=week_start_saturday(today)
    kpis=[
        {"label":"پیگیری امروز","count":active.filter(next_followup__date=today).count(),"icon":"calendar-check","url":url(today,"day")},
        {"label":"پیگیری عقب‌افتاده","count":overdue.count(),"icon":"calendar-clock","url":"#overdue"},
        {"label":"برنامه این هفته","count":active.filter(next_followup__date__gte=this_week,next_followup__date__lt=this_week+timedelta(days=7)).count(),"icon":"calendar-days","url":url(today,"week")},
        {"label":"بدون زمان پیگیری","count":active.filter(next_followup__isnull=True).count(),"icon":"calendar-x","url":reverse("platform_admin:sales_list")+"?stage=unscheduled&"+urlencode({"responsible":responsible})},
    ]
    return render(request,"platform_admin/sales_calendar.html",{
        "days":days,"today":today,"selected":selected,"view":view,"responsible":responsible,
        "previous":previous,"next":following,"prev_url":url(previous),"next_url":url(following),"today_url":url(today),
        "views":[{"key":k,"label":label,"url":url(selected,k)} for k,label in (("day","روزانه"),("week","هفتگی"),("month","ماهانه"))],
        "month_label":f"{JALALI_MONTH_NAMES_FA[jm-1]} {jy}","range_label":jalali_range_label(start,end-timedelta(days=1)),
        "kpis":kpis,"overdue_count":overdue.count(),"overdue":overdue[:30],"form":form,
        "selected_iso":selected.isoformat(),"today_iso":today.isoformat(),"schedule_url":url(),
    })
