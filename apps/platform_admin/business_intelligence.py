"""Privacy-minimal, salon-level product intelligence using recorded business events."""
import csv
from datetime import datetime,time,timedelta
from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.functions import TruncDate
from django.db.models import Count,Sum,Exists,OuterRef,F,Q,Subquery,FloatField,ExpressionWrapper
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.urls import reverse
from urllib.parse import urlencode
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET,require_http_methods
from apps.core.utils.dates import to_jalali
from apps.platform_admin.guards import platform_required
from apps.platform_admin.marketing_campaigns import JalaliDateField
from apps.platform_admin.models import PlatformActivityEvent,PlatformSubscriptionOrder,ProductRoadmapItem
from apps.salons.models import Salon

VALUE_EVENTS=("appointment_completed","invoice_created")


def midnight(day):
    return timezone.make_aware(datetime.combine(day,time.min))


def window(request):
    raw=request.GET.get("days","30")
    return int(raw) if raw in ("7","30","90") else 30


def ratio(n,d):
    return round(100*n/d,1) if d else None


def product_metrics(days=30,now=None):
    now=now or timezone.now()
    start=midnight(timezone.localdate(now)-timedelta(days=days-1))
    salons=Salon.objects.filter(created_at__lte=now)
    events=PlatformActivityEvent.objects.filter(Q(occurred_at__gte=F("salon__created_at")),occurred_at__gte=start,occurred_at__lte=now,
        kind__in=PlatformActivityEvent.Kind.values)
    observed=events.order_by().values("salon_id").distinct().count()
    by_kind={r["kind"]:r for r in events.order_by().values("kind").annotate(salons=Count("salon_id",distinct=True),volume=Sum("count"))}
    rows=[]
    for kind,label in PlatformActivityEvent.Kind.choices:
        row=by_kind.get(kind,{})
        n=row.get("salons",0)
        rows.append({"label":label,"salons":n,"volume":row.get("volume",0),"rate":ratio(n,observed)})
    week=midnight(timezone.localdate(now)-timedelta(days=6))
    north=PlatformActivityEvent.objects.filter(Q(occurred_at__gte=F("salon__created_at")),kind__in=VALUE_EVENTS,occurred_at__gte=week,occurred_at__lte=now).order_by().values("salon_id").distinct().count()
    return {"days":days,"registered":salons.count(),"new":salons.filter(created_at__gte=start).count(),
        "observed":observed,"north":north,"rows":rows}


def cohort_rows(now=None, weeks=12):
    now=now or timezone.now()
    today=timezone.localdate(now)
    current=today-timedelta(days=(today.weekday()+2)%7)
    rows=[]
    for offset in range(weeks,0,-1):
        start=midnight(current-timedelta(weeks=offset))
        end=start+timedelta(days=7)
        base=Salon.objects.filter(created_at__gte=start,created_at__lt=end)
        total=base.count()
        cells=[]
        for i in range(5):
            # Equal elapsed 7-day windows per salon, not calendar-week survival.
            left=F("salon__created_at")+timedelta(days=7*i)
            right=F("salon__created_at")+timedelta(days=7*(i+1))
            mature=base.filter(created_at__lte=now-timedelta(days=7*(i+1)))
            denominator=mature.count()
            event=PlatformActivityEvent.objects.filter(salon_id=OuterRef("pk"),kind__in=VALUE_EVENTS,
                occurred_at__gte=left,occurred_at__lt=right,occurred_at__lte=now)
            active=mature.filter(Exists(event)).count()
            cells.append({"eligible":denominator,"active":active,"rate":ratio(active,denominator)})
        rows.append({"start":timezone.localdate(start),"total":total,"cells":cells})
    return rows


def journey_metrics(now=None, days=90):
    now=now or timezone.now()
    horizon=timedelta(days=30)
    base=Salon.objects.filter(created_at__gte=now-timedelta(days=days),created_at__lte=now-horizon)
    base=base.annotate(deadline=F("created_at")+horizon)
    setup=Q(settings__onboarding_completed_at__gte=F("created_at"),settings__onboarding_completed_at__lte=F("deadline"))
    activity=PlatformActivityEvent.objects.filter(salon_id=OuterRef("pk"),kind__in=VALUE_EVENTS,
        occurred_at__gte=OuterRef("settings__onboarding_completed_at"),occurred_at__lte=OuterRef("deadline")).order_by("occurred_at","pk")
    base=base.annotate(first_value=Subquery(activity.values("occurred_at")[:1]))
    activated=setup & Q(first_value__isnull=False)
    paid=PlatformSubscriptionOrder.objects.filter(salon_id=OuterRef("pk"),status="verified",verified_at__gte=OuterRef("first_value"),verified_at__lte=OuterRef("deadline"))
    base=base.annotate(paid_after=Exists(paid))
    counts=[base.count(),base.filter(setup).count(),base.filter(activated).count(),base.filter(activated,paid_after=True).count()]
    labels=["ثبت‌نام","تکمیل راه‌اندازی","اولین تکمیل نوبت یا صدور فاکتور","خرید تأییدشده پس از فعال‌سازی"]
    return [{"label":label,"count":n,"rate":ratio(n,counts[0]),"step_rate":ratio(n,counts[i-1]) if i else ratio(n,n)} for i,(label,n) in enumerate(zip(labels,counts))]


@platform_required
@require_GET
def dashboard(request):
    days = window(request)
    now = timezone.now()
    today = timezone.localdate(now)
    first = today - timedelta(days=days-1)
    data = product_metrics(days, now)
    events = PlatformActivityEvent.objects.filter(
        occurred_at__gte=midnight(first), occurred_at__lte=now,
        kind__in=PlatformActivityEvent.Kind.values,
    ).filter(occurred_at__gte=F("salon__created_at")).order_by()
    daily = {row["day"]: row["salons"] for row in events.annotate(
        day=TruncDate("occurred_at", tzinfo=timezone.get_current_timezone())
    ).values("day").annotate(salons=Count("salon_id", distinct=True))}
    counts = [daily.get(first + timedelta(days=i), 0) for i in range(days)]
    maximum = max(max(counts), 1)
    data["chart_points"] = " ".join(
        f"{20 + i*560/(days-1):.2f},{126 - count*106/maximum:.2f}"
        for i, count in enumerate(counts)
    )
    data["chart_max"] = maximum
    data["chart_has_activity"] = any(counts)
    data["chart_ticks"] = [
        {"x": round(20+i*560/(days-1), 2), "day": first+timedelta(days=i)}
        for i in (0, (days-1)//4, (days-1)//2, 3*(days-1)//4, days-1)
    ]
    return render(request,"platform_admin/bi_dashboard.html",data)


@platform_required
@require_GET
def cohorts(request):
    raw = request.GET.get("weeks", "12")
    period = int(raw) if raw in ("4", "8", "12") else 12
    show_empty = request.GET.get("empty") == "1"
    rows = cohort_rows(weeks=period)
    totals = []
    for i in range(5):
        eligible = sum(row["cells"][i]["eligible"] for row in rows)
        active = sum(row["cells"][i]["active"] for row in rows)
        totals.append({"week": i+1, "eligible": eligible, "active": active,
                       "rate": ratio(active, eligible)})
    for row in rows:
        for cell in row["cells"]:
            rate = cell["rate"]
            cell["tone"] = "missing" if rate is None else (
                "zero" if rate == 0 else "low" if rate <= 25 else
                "mid" if rate <= 50 else "high" if rate <= 75 else "full"
            )
    segments = []
    segment = []
    points = []
    for total in totals:
        if total["rate"] is None:
            if segment:
                segments.append(" ".join(segment))
                segment = []
            continue
        x = 40 + (total["week"]-1)*130
        y = 120 - total["rate"]
        segment.append(f"{x},{y:.2f}")
        points.append({"x": x, "y": f"{y:.2f}", **total})
    if segment:
        segments.append(" ".join(segment))
    return render(request, "platform_admin/bi_cohorts.html", {
        "title": "تحلیل گروهی سالن‌ها",
        "rows": [row for row in rows if show_empty or row["total"]],
        "weeks": range(1, 6), "period": period, "show_empty": show_empty,
        "registered": sum(row["total"] for row in rows),
        "group_count": sum(bool(row["total"]) for row in rows),
        "empty_count": sum(not row["total"] for row in rows),
        "first": totals[0], "last": totals[-1], "totals": totals,
        "chart_segments": segments, "chart_points": points,
    })


@platform_required
@require_GET
def journey(request):
    raw = request.GET.get("days", "90")
    days = int(raw) if raw in ("60", "90", "180") else 90
    rows = journey_metrics(days=days)
    icons = ("user-plus", "check-circle", "zap", "wallet")
    kpis = ("ثبت‌نام واجد شرایط", "نرخ تکمیل راه‌اندازی", "نرخ فعال‌سازی", "نرخ تبدیل به خرید")
    transitions = ("ثبت‌نام تا راه‌اندازی", "راه‌اندازی تا فعال‌سازی", "فعال‌سازی تا خرید")
    drops = []
    for i, row in enumerate(rows):
        row["icon"] = icons[i]
        row["kpi"] = kpis[i]
        if i:
            previous = rows[i-1]["count"]
            row["previous_count"] = previous
            lost = previous - row["count"]
            row["lost"] = lost
            row["drop_rate"] = ratio(lost, previous)
            row["transition"] = transitions[i-1]
            drops.append(row)
    measurable = [row for row in drops if row["previous_count"] and row["lost"] > 0]
    bottleneck = max(measurable, key=lambda row: (row["drop_rate"], row["lost"])) if measurable else None
    return render(request, "platform_admin/bi_journey.html", {
        "rows": rows, "days": days, "eligible": rows[0]["count"],
        "drops": drops, "bottleneck": bottleneck,
    })


@platform_required
@require_GET
def quality(request):
    now = timezone.now()
    events = PlatformActivityEvent.objects.all()
    orders = PlatformSubscriptionOrder.objects.filter(status="verified")
    valid_events = events.filter(kind__in=PlatformActivityEvent.Kind.values,
                                 occurred_at__lte=now, occurred_at__gte=F("salon__created_at"))
    salons = Salon.objects.all()
    missing = salons.exclude(pk__in=valid_events.values("salon_id"))
    specs = [
        ("future", "رویداد با تاریخ آینده", "اعتبار رویدادها", "زمان رویداد از زمان بررسی جلوتر است.", "error", events.filter(occurred_at__gt=now), "event"),
        ("before", "رویداد پیش از ثبت سالن", "اعتبار رویدادها", "زمان رویداد پیش از ایجاد سالن ثبت شده است.", "error", events.filter(occurred_at__lt=F("salon__created_at")), "event"),
        ("kind", "نوع رویداد نامعتبر", "اعتبار رویدادها", "نوع رویداد در فهرست مجاز محصول نیست.", "error", events.exclude(kind__in=PlatformActivityEvent.Kind.values), "event"),
        ("coverage", "سالن بدون رویداد معتبر", "پوشش اطلاعات", "ممکن است سالن تازه ثبت شده باشد یا هنوز فعالیتی ثبت نکرده باشد؛ این مورد الزاماً خطا نیست.", "warning", missing, "salon"),
        ("missing_verified", "سفارش تأییدشده بدون زمان تأیید", "سلامت داده‌های مالی", "زمان تأیید سفارش ثبت نشده است.", "error", orders.filter(verified_at__isnull=True), "order"),
        ("early_verified", "سفارش تأییدشده پیش از ایجاد", "سلامت داده‌های مالی", "زمان تأیید پیش از زمان ایجاد سفارش است.", "error", orders.filter(verified_at__lt=F("created_at")), "order"),
    ]
    selected = request.GET.get("detail", "")
    state = request.GET.get("state", "")
    if state not in ("ok", "warning", "error"):
        state = ""
    checks = []
    detail = None
    missing_count = 0
    for key, label, group, description, severity, qs, kind in specs:
        count = qs.count()
        if key == "coverage":
            missing_count = count
        row = {"key": key, "label": label, "group": group, "description": description,
               "count": count, "state": severity if count else "ok"}
        checks.append(row)
        if selected == key:
            records = qs.order_by("pk")
            if kind != "salon":
                records = records.select_related("salon")
            detail = {**row, "kind": kind, "page": Paginator(records, 20).get_page(request.GET.get("page"))}
    summary = {key: sum(row["state"] == key for row in checks) for key in ("ok", "warning", "error")}
    salon_count = salons.count()
    covered = max(0, salon_count - missing_count)
    coverage = ratio(covered, salon_count)
    return_url = reverse("platform_admin:bi_quality")
    if state:
        return_url += "?" + urlencode({"state": state})
    return render(request, "platform_admin/bi_quality.html", {
        "checks": [row for row in checks if not state or row["state"] == state],
        "issues": [row for row in checks if row["count"]],
        "summary": summary, "total": len(checks), "state": state,
        "checked_at": timezone.localtime(now), "covered": covered, "salon_count": salon_count,
        "coverage": coverage, "detail": detail, "return_url": return_url,
        "ok_angle": summary["ok"] * 360 / len(checks),
        "warning_angle": (summary["ok"] + summary["warning"]) * 360 / len(checks),
    })


class RoadmapForm(forms.ModelForm):
    target_on=JalaliDateField(required=False,label="موعد شمسی")
    class Meta:
        model=ProductRoadmapItem
        fields=("title","problem","evidence","reach","impact","confidence","effort","status","target_on","owner")
        labels={"title":"عنوان","problem":"مسئله","evidence":"شواهد و مبنای برآورد","reach":"تعداد سالن هدف در ۹۰ روز","impact":"اثر","confidence":"اطمینان درصد","effort":"نفرروز تلاش","status":"وضعیت","owner":"مسئول"}
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields["owner"].queryset=get_user_model().objects.filter(is_active=True,is_superuser=True)
        for field in self.fields.values():
            field.widget.attrs["class"] = (field.widget.attrs.get("class", "") + " input-field").strip()
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs["rows"] = 3
        self.fields["owner"].empty_label = "بدون مسئول"
        if self.initial.get("target_on"):
            self.initial["target_on"]=to_jalali(self.initial["target_on"])
    def clean(self):
        data=super().clean()
        if not 0<=(data.get("confidence") if data.get("confidence") is not None else -1)<=100:
            self.add_error("confidence","اطمینان باید ۰ تا ۱۰۰ باشد.")
        if (data.get("effort") or 0)<1:
            self.add_error("effort","حداقل یک نفرروز.")
        return data


@platform_required
@require_http_methods(["GET","POST"])
@transaction.atomic
def roadmap(request,pk=None):
    item=get_object_or_404(ProductRoadmapItem.objects.select_for_update(),pk=pk) if pk else None
    form=RoadmapForm(request.POST if request.method=="POST" else None,instance=item)
    choices = list(ProductRoadmapItem._meta.get_field("status").choices)
    q = request.GET.get("q", "").strip()[:200]
    status = request.GET.get("status", "")
    if status not in dict(choices):
        status = ""
    owner = request.GET.get("owner", "")
    owners = list(get_user_model().objects.filter(is_active=True, is_superuser=True))
    if owner not in ("", "none") and owner not in {str(user.pk) for user in owners}:
        owner = ""
    layout = "board" if request.GET.get("view") == "board" else "list"
    sort = request.GET.get("sort", "priority")
    if sort not in ("priority", "newest", "due"):
        sort = "priority"
    params = {"q": q, "status": status, "owner": owner, "view": layout, "sort": sort}
    query = urlencode(params)
    base_url = reverse("platform_admin:bi_roadmap")
    return_url = base_url + "?" + query
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect(return_url)
    all_items = ProductRoadmapItem.objects.all()
    counts = {r["status"]: r["total"] for r in all_items.values("status").annotate(total=Count("pk")).order_by()}
    qs = all_items.select_related("owner").annotate(
        score=ExpressionWrapper(1.0*F("reach")*F("impact")*F("confidence")/100/F("effort"), output_field=FloatField()))
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(problem__icontains=q))
    if status:
        qs = qs.filter(status=status)
    if owner == "none":
        qs = qs.filter(owner__isnull=True)
    elif owner:
        qs = qs.filter(owner_id=owner)
    ordering = {"priority": ("-score", "pk"), "newest": ("-created_at", "-pk"),
                "due": (F("target_on").asc(nulls_last=True), "-score", "pk")}
    qs = qs.order_by(*ordering[sort])
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    board = []
    if layout == "board":
        for key, label in choices:
            if status and key != status:
                continue
            column = qs.filter(status=key)
            board.append({"key": key, "label": label, "count": column.count(),
                          "items": list(column[:25])})
    if layout == "list" and page.number > 1:
        return_url += "&page=" + str(page.number)
    return render(request, "platform_admin/bi_roadmap.html", {
        "form": form, "item": item, "page": page, "board": board,
        "show_form": bool(pk or request.method == "POST" or request.GET.get("new") == "1"),
        "return_url": return_url, "new_url": return_url + "&new=1",
        "query": query, "q": q, "status": status, "owner": owner,
        "layout": layout, "sort": sort, "choices": choices, "owners": owners,
        "total": sum(counts.values()), "waiting": counts.get("idea", 0)+counts.get("planned", 0),
        "doing": counts.get("doing", 0), "done": counts.get("done", 0),
        "views": [(key, label, base_url + "?" + urlencode({**params, "view": key}))
                  for key, label in (("list", "فهرست"), ("board", "کانبان"))],
    })


@platform_required
@require_GET
def export(request):
    response=HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"]='attachment; filename="beautyos-product-metrics.csv"'
    response["Cache-Control"]="no-store"
    response.write("\ufeff")
    writer=csv.writer(response)
    data=product_metrics(window(request))
    writer.writerow(["بازه روز","امکان","تعداد سالن","حجم ثبت‌شده","درصد از سالن‌های مشاهده‌شده"])
    for row in data["rows"]:
        writer.writerow([data["days"],row["label"],row["salons"],row["volume"],row["rate"] if row["rate"] is not None else ""])
    return response
