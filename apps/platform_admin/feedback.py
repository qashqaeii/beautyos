"""Operator-recorded customer responses, not automatically collected surveys."""
from datetime import timedelta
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


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = CustomerFeedback
        fields = ("salon", "kind", "score", "comment", "source", "received_at")
        labels = {"salon": "سالن", "kind": "نوع بازخورد", "score": "امتیاز مشتری",
                  "comment": "شرح پاسخ", "source": "منبع پاسخ (تماس، فرم و ...)", "received_at": "زمان دریافت"}
        widgets = {"received_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
                   "comment": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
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
    csat = qs.filter(kind="csat").aggregate(total=Count("pk"), satisfied=Count("pk", filter=Q(score__gte=4)))
    nps = qs.filter(kind="nps").aggregate(total=Count("pk"), promoters=Count("pk", filter=Q(score__gte=9)),
                                        detractors=Count("pk", filter=Q(score__lte=6)))
    return {"csat": round(100*csat["satisfied"]/csat["total"], 1) if csat["total"] else None,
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
                        initial={"kind": kind, "received_at": timezone.localtime()})
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.recorded_by = request.user
        item.save()
        return redirect("platform_admin:customer_feedback")
    qs = CustomerFeedback.objects.select_related("salon", "recorded_by")
    if kind:
        qs = qs.filter(kind=kind)
    status = request.GET.get("status", "")
    if status in CustomerFeedback.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    return render(request, "platform_admin/customer_feedback.html", {
        "form": form, "metrics": feedback_metrics(days=days), "days": days,
        "kind": kind, "status": status, "kinds": CustomerFeedback.Kind.choices,
        "statuses": CustomerFeedback.Status.choices,
        "page": Paginator(qs, 25).get_page(request.GET.get("page")),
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
