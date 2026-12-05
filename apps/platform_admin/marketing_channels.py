"""Explicit channel registry; no automatic attribution from matching strings."""
from urllib.parse import urlencode
from django import forms
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import MarketingChannel, MarketingCampaign


class ChannelForm(forms.ModelForm):
    class Meta:
        model = MarketingChannel
        fields = ("name", "code", "kind", "is_active", "note")
        labels = {"name": "عنوان کانال", "code": "شناسه لاتین یکتا", "kind": "نوع کانال",
                  "is_active": "فعال", "note": "توضیحات"}
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.error_messages.update({"required": "تکمیل این فیلد الزامی است.", "invalid": "مقدار واردشده معتبر نیست.", "unique": "این شناسه قبلاً ثبت شده است."})
        self.fields["name"].widget.attrs["placeholder"] = "مثلاً اینستاگرام"
        self.fields["code"].widget.attrs.update({"dir": "ltr", "placeholder": "instagram"})
        self.fields["note"].widget = forms.Textarea(attrs={"rows": 2, "maxlength": 300})
        self.fields["kind"].widget = forms.RadioSelect(choices=[(key, label) for key, label in self.fields["kind"].choices if key])
        if self.instance.pk:
            self.fields["code"].disabled = True

    def clean_code(self):
        code = self.cleaned_data["code"]
        if self.instance.pk and self.instance.code != code:
            raise forms.ValidationError("شناسه کانال پس از ایجاد ثابت است.")
        return code


@platform_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def desk(request, pk=None):
    instance = get_object_or_404((MarketingChannel.objects.select_for_update() if request.method == "POST" else MarketingChannel.objects), pk=pk) if pk else None
    form = ChannelForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            if MarketingChannel.objects.filter(code=form.cleaned_data["code"]).exclude(pk=pk).exists():
                form.add_error("code", "این شناسه قبلاً ثبت شده است.")
            else:
                raise
        else:
            filters = {key: request.GET[key] for key in ("q", "kind", "state", "layout", "page") if key in request.GET}
            return redirect(reverse("platform_admin:marketing_channels") + ("?" + urlencode(filters) if filters else ""))
    channels = MarketingChannel.objects.annotate(
        campaign_count=Count("campaigns"),
        active_count=Count("campaigns", filter=Q(campaigns__status="active")),
    ).order_by("name", "pk")
    kinds = MarketingChannel._meta.get_field("kind").choices
    q = request.GET.get("q", "").strip()[:100]
    kind = request.GET.get("kind", "")
    state = request.GET.get("state", "")
    layout = "table" if request.GET.get("layout") == "table" else "grid"
    if q:
        channels = channels.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(note__icontains=q))
    if kind in dict(kinds):
        channels = channels.filter(kind=kind)
    else:
        kind = ""
    if state in ("active", "inactive"):
        channels = channels.filter(is_active=state == "active")
    else:
        state = ""
    query = urlencode({key: value for key, value in {"q": q, "kind": kind, "state": state, "layout": layout}.items() if value})
    has_filters = bool(q or kind or state)
    page = Paginator(channels, 24).get_page(request.GET.get("page"))
    directory_query = query + ("&page=" + str(page.number) if page.number > 1 else "")
    return render(request, "platform_admin/marketing_channels.html", {
        "q": q, "kind": kind, "state": state, "layout": layout, "kinds": kinds,
        "query": query, "directory_query": directory_query, "has_filters": has_filters, "show_form": bool(pk or request.method == "POST" or request.GET.get("new") == "1"),
        "inactive_usage": MarketingCampaign.objects.filter(channel_ref__is_active=False, status="active").count(),
        "form": form, "instance": instance,
        "page": page,
        "unmapped": MarketingCampaign.objects.filter(channel_ref__isnull=True).count(),
    })
