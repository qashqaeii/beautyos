"""Operator-recorded customer responses, not automatically collected surveys."""
from datetime import timedelta
from urllib.parse import urlencode
from apps.core.widgets import JalaliDateWidget
from django.urls import reverse
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import CustomerFeedback


class FeedbackDateTimeWidget(forms.MultiWidget):
    def __init__(self):
        super().__init__([JalaliDateWidget(attrs={"portal_target":"#sub-plan-dialog","aria-label":"تاریخ دریافت"}, max_iso="today"), forms.TimeInput(format="%H:%M", attrs={"type":"time","aria-label":"ساعت دریافت"})])

    def decompress(self, value):
        if not value:
            return [None, None]
        if isinstance(value, str):
            from django.utils.dateparse import parse_datetime
            value = parse_datetime(value)
        if not value:
            return [None, None]
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return [value.date(), value.time().replace(second=0, microsecond=0)]

    def value_from_datadict(self, data, files, name):
        if name in data and name+"_0" not in data:
            return data.get(name)
        day, clock = super().value_from_datadict(data, files, name)
        return f"{day}T{clock}" if day and clock else ""


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = CustomerFeedback
        fields = ("salon", "kind", "score", "comment", "source", "received_at")
        labels = {"salon": "سالن", "kind": "نوع بازخورد", "score": "امتیاز مشتری",
                  "comment": "شرح پاسخ", "source": "منبع پاسخ (تماس، فرم و ...)", "received_at": "زمان دریافت"}
        widgets = {"received_at": FeedbackDateTimeWidget(),
                   "comment": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["salon"].empty_label = "انتخاب سالن"
        self.fields["kind"].choices = [("", "انتخاب نوع بازخورد")] + [(key, label) for key, label in self.fields["kind"].choices if key]
        self.fields["source"].widget.attrs["placeholder"] = "مثلاً تماس تلفنی یا فرم نظرسنجی"
        for field in self.fields.values():
            field.error_messages.update({"required":"تکمیل این فیلد الزامی است.", "invalid":"مقدار واردشده معتبر نیست."})
        self.fields["score"].help_text = "CSAT: ۱ تا ۵؛ NPS: صفر تا ۱۰؛ سایر موارد بدون امتیاز"
        for field in self.fields.values():
            field.widget.attrs["class"] = "input-field"

    def clean(self):
        data = super().clean()
        kind, score = data.get("kind"), data.get("score")
        if kind == "csat" and (score is None or not 1 <= score <= 5):
            self.add_error("score", "امتیاز رضایت باید بین ۱ و ۵ باشد.")
        elif kind == "nps" and (score is None or not 0 <= score <= 10):
            self.add_error("score", "امتیاز وفاداری باید بین صفر و ۱۰ باشد.")
        elif kind in ("feature", "interview", "complaint"):
            if score is not None:
                self.add_error("score", "این نوع بازخورد امتیاز ندارد.")
            if not data.get("comment", "").strip():
                self.add_error("comment", "شرح بازخورد الزامی است.")
        if data.get("received_at") and data["received_at"] > timezone.now():
            self.add_error("received_at", "زمان دریافت نمی‌تواند در آینده باشد.")
        return data


def feedback_metrics(*, days=30, now=None):
    now = now or timezone.now()
    qs = CustomerFeedback.objects.filter(received_at__gte=now-timedelta(days=days), received_at__lte=now)
    csat = qs.filter(kind="csat", score__range=(1,5)).aggregate(total=Count("pk"), satisfied=Count("pk", filter=Q(score__gte=4)))
    nps = qs.filter(kind="nps", score__range=(0,10)).aggregate(total=Count("pk"), promoters=Count("pk", filter=Q(score__gte=9)),
                                        detractors=Count("pk", filter=Q(score__lte=6)))
    return {"total": qs.count(), "csat": round(100*csat["satisfied"]/csat["total"], 1) if csat["total"] else None,
            "csat_n": csat["total"], "nps": round(100*(nps["promoters"]-nps["detractors"])/nps["total"], 1) if nps["total"] else None,
            "nps_n": nps["total"], "promoters": nps["promoters"], "detractors": nps["detractors"],
            "passives": nps["total"]-nps["promoters"]-nps["detractors"]}


@platform_required
@require_http_methods(["GET", "POST"])
def feedback_desk(request):
    kind = request.GET.get("kind", "")
    if kind not in CustomerFeedback.Kind.values:
        kind = ""
    days = int(request.GET.get("days")) if request.GET.get("days") in ("7", "30", "90") else 30
    form = FeedbackForm(request.POST if request.method == "POST" else None,
                        initial={"kind": "complaint" if request.GET.get("scope") == "complaints" else kind, "received_at": timezone.localtime()})
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.recorded_by = request.user
        item.save()
        return redirect("platform_admin:customer_feedback")
    qs = CustomerFeedback.objects.select_related("salon", "recorded_by")
    status = request.GET.get("status", "")
    if status not in CustomerFeedback.Status.values:
        status = ""
    q = request.GET.get("q", "").strip()[:100]
    scope = request.GET.get("scope", "")
    if scope not in ("detractors", "features", "new", "complaints"):
        scope = ""
    source = request.GET.get("source", "").strip()[:120]
    now = timezone.now()
    recent = qs.filter(received_at__gte=now-timedelta(days=days), received_at__lte=now)
    pending = recent.exclude(status="closed")
    low = Q(kind="nps",score__range=(0,6)) | Q(kind="csat",score__range=(1,2))
    actions = {"detractors":pending.filter(low).count(), "features":pending.filter(kind="feature").count(), "new":recent.filter(status="new").count()}
    # Unresolved complaints remain actionable even outside the analytics window.
    unresolved_complaints = qs.filter(kind="complaint", received_at__lte=now).exclude(status="closed")
    actions["complaints"] = unresolved_complaints.count()
    if scope == "complaints":
        kind = "complaint"
    qs = unresolved_complaints if scope == "complaints" else recent
    if kind:
        qs = qs.filter(kind=kind)
    if status:
        qs = qs.filter(status=status)
    if q:
        match = Q(salon__name__icontains=q)|Q(comment__icontains=q)
        if q.isascii() and q.isdigit() and len(q)<19:
            match |= Q(pk=int(q))
        qs = qs.filter(match)
    if source:
        qs = qs.filter(source__icontains=source)
    if scope == "detractors":
        qs = qs.exclude(status="closed").filter(low)
    elif scope == "features":
        qs = qs.exclude(status="closed").filter(kind="feature")
    elif scope == "new":
        qs = qs.filter(status="new")
    params = {"days":days, "kind":kind, "status":status, "q":q, "scope":scope, "source":source}
    query = urlencode(params)
    page = Paginator(qs,25).get_page(request.GET.get("page"))
    detail = None
    raw = request.GET.get("detail","")
    if raw.isascii() and raw.isdigit() and len(raw)<19:
        detail = get_object_or_404(qs,pk=int(raw))
    metrics = feedback_metrics(days=days,now=now)
    distribution = []
    for key,label in (("promoters","Promoters"),("passives","Passives"),("detractors","Detractors")):
        count = metrics[key]
        distribution.append({"key":key,"label":label,"count":count,"pct":round(100*count/metrics["nps_n"],1) if metrics["nps_n"] else 0})
    # Non-overlapping seven-day cohorts; no invented values for missing samples.
    trend = []
    for offset in range(days-1,-1,-7):
        start = now-timedelta(days=offset+1)
        end = min(start+timedelta(days=7),now)
        bucket = recent.filter(kind="csat",score__range=(1,5),received_at__gte=start,received_at__lt=end)
        counts = bucket.aggregate(n=Count("pk"), satisfied=Count("pk",filter=Q(score__gte=4)))
        trend.append({"date":timezone.localtime(start),"n":counts["n"],"value":round(100*counts["satisfied"]/counts["n"],1) if counts["n"] else None})
    return render(request, "platform_admin/customer_feedback.html", {
        "form":form,"metrics":metrics,"days":days,"kind":kind,"status":status,"kinds":CustomerFeedback.Kind.choices,
        "statuses":CustomerFeedback.Status.choices,"page":page,"q":q,"source":source,"scope":scope,"query":query,
        "detail":detail,"show_form":request.method=="POST" or request.GET.get("new")=="1",
        "distribution":distribution,"actions":actions,"trend":trend,"trend_has_data":any(x["n"] for x in trend),
    })


@platform_required
@require_POST
@transaction.atomic
def feedback_status(request, pk):
    status = request.POST.get("status", "")
    if status not in CustomerFeedback.Status.values:
        return HttpResponseBadRequest("وضعیت نامعتبر")
    item = get_object_or_404(CustomerFeedback.objects.select_for_update(), pk=pk)
    item.status = status
    item.save(update_fields=["status", "updated_at"])
    return redirect("platform_admin:customer_feedback")
