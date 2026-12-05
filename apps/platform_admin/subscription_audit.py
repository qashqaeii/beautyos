"""Read-only subscription audit workspace using the existing transition log."""
import csv
from urllib.parse import urlencode

from django import forms
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseNotAllowed, StreamingHttpResponse
from django.shortcuts import get_object_or_404, render
from django.contrib.auth import get_user_model

from apps.core.widgets import JalaliDateWidget
from apps.core.templatetags.format_tags import fa_jalali_datetime
from apps.platform_admin.models import SalonSubscription, SubscriptionChangeLog

Log = SubscriptionChangeLog
STATUS = dict(SalonSubscription.Status.choices)
SOURCES = {"operator": "اقدام مدیر", "system": "سیستم", "verified_provider": "سرویس تأیید پرداخت"}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


class AuditFilters(forms.Form):
    q = forms.CharField(required=False, max_length=200, label="جستجوی سالن، شناسه یا دلیل")
    source = forms.ChoiceField(required=False, choices=[("", "همه منابع"), *SOURCES.items()], label="منبع رویداد")
    actor = forms.ModelChoiceField(required=False, queryset=get_user_model().objects.none(), label="مسئول اقدام", empty_label="همه مسئولان")
    before = forms.ChoiceField(required=False, choices=[("", "همه"), ("initial", "ثبت اولیه"), *STATUS.items()], label="وضعیت قبلی")
    after = forms.ChoiceField(required=False, choices=[("", "همه"), *STATUS.items()], label="وضعیت جدید")
    event_type = forms.ChoiceField(required=False, choices=[("", "همه تغییرات"), ("initial", "ثبت اولیه"), ("status", "تغییر وضعیت"), ("validity", "تغییر اعتبار")], label="نوع تغییر")
    start = forms.DateField(required=False, widget=JalaliDateWidget(), label="از تاریخ")
    end = forms.DateField(required=False, widget=JalaliDateWidget(), label="تا تاریخ")
    sort = forms.ChoiceField(required=False, choices=[("", "جدیدترین"), ("oldest", "قدیمی‌ترین")], label="ترتیب")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["actor"].queryset = get_user_model().objects.filter(
            pk__in=Log.objects.exclude(actor_id=None).values("actor_id")
        ).order_by("pk")

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            raise forms.ValidationError("تاریخ شروع نباید بعد از پایان باشد.")
        return data


def describe(row):
    row.before_label = STATUS.get(row.old_status, row.old_status) if row.old_status else "ثبت اولیه"
    row.source_label = SOURCES.get(row.source, row.source or "نامشخص")
    row.actor_label = row.actor.get_username() if row.actor_id and row.actor else "ثبت نشده"
    row.event_label = "ثبت اولیه" if not row.old_status else (
        "تغییر وضعیت و اعتبار" if row.old_status != row.new_status and row.old_ends_at != row.new_ends_at else
        "تغییر وضعیت" if row.old_status != row.new_status else
        "تغییر اعتبار" if row.old_ends_at != row.new_ends_at else "تغییر ثبت‌شده")
    return row


def filtered_logs(form):
    from django.db.models import F
    rows = Log.objects.select_related("subscription__salon", "actor")
    if not form.is_valid():
        return rows.none()
    data = form.cleaned_data
    q = data.get("q", "").strip()
    if q:
        match = Q(subscription__salon__name__icontains=q) | Q(reason__icontains=q)
        number = q.translate(DIGITS).lstrip("#")
        if number.isascii() and number.isdigit() and len(number) < 19:
            match |= Q(pk=int(number)) | Q(subscription_id=int(number))
        rows = rows.filter(match)
    for key, field in (("source", "source"), ("actor", "actor"), ("after", "new_status")):
        if data.get(key):
            rows = rows.filter(**{field: data[key]})
    if data.get("before"):
        rows = rows.filter(old_status="" if data["before"] == "initial" else data["before"])
    if data.get("event_type") == "initial":
        rows = rows.filter(old_status="")
    elif data.get("event_type") == "status":
        rows = rows.exclude(old_status="").exclude(old_status=F("new_status"))
    elif data.get("event_type") == "validity":
        rows = rows.exclude(old_status="").filter(Q(old_ends_at__isnull=True) | ~Q(old_ends_at=F("new_ends_at")))
    if data.get("start"):
        rows = rows.filter(changed_at__date__gte=data["start"])
    if data.get("end"):
        rows = rows.filter(changed_at__date__lte=data["end"])
    return rows.order_by("changed_at", "pk") if data.get("sort") == "oldest" else rows.order_by("-changed_at", "-pk")


def safe_csv(value):
    value = str(value if value is not None else "")
    # Prevent spreadsheet formula execution, including leading whitespace.
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value


class Echo:
    def write(self, value):
        return value


def export_csv(rows):
    writer = csv.writer(Echo())
    def stream():
        yield "\ufeff"
        yield writer.writerow(["شناسه رویداد", "شناسه اشتراک", "سالن", "نوع تغییر", "وضعیت قبلی", "وضعیت جدید", "مسئول", "منبع", "زمان", "اعتبار قبلی", "اعتبار جدید", "دلیل"])
        for row in rows.iterator(chunk_size=500):
            describe(row)
            yield writer.writerow([safe_csv(value) for value in (
                row.pk, row.subscription_id, row.subscription.salon.name, row.event_label,
                row.before_label, row.get_new_status_display(), row.actor_label, row.source_label,
                fa_jalali_datetime(row.changed_at), fa_jalali_datetime(row.old_ends_at),
                fa_jalali_datetime(row.new_ends_at), row.reason)])
    response = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="subscription-audit.csv"'
    response["Cache-Control"] = "private, no-store"
    return response


def audit_workspace(request, tabs):
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    form = AuditFilters(request.GET)
    rows = filtered_logs(form)
    if request.GET.get("export") == "csv":
        if not form.is_valid():
            return HttpResponseBadRequest("Invalid audit filters")
        return export_csv(rows)
    params = {"tab": "history", **{k: request.GET[k] for k in form.fields if request.GET.get(k)}}
    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    page.object_list = [describe(row) for row in page.object_list]
    detail = None
    raw = request.GET.get("event", "")
    if raw.isascii() and raw.isdigit() and len(raw) < 19:
        detail = describe(get_object_or_404(rows, pk=int(raw)))
    response = render(request, "platform_admin/subscriptions.html", {
        "tabs": tabs, "tab": "history", "audit_form": form, "page": page,
        "audit_detail": detail, "page_query": urlencode(params),
        "audit_return": urlencode({**params, "page": page.number}),
        "audit_filtered": len(params) > 1,
    })
    response["Cache-Control"] = "private, no-store"
    return response
