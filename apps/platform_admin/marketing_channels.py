"""Explicit channel registry; no automatic attribution from matching strings."""
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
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
    def clean_code(self):
        code = self.cleaned_data["code"]
        if self.instance.pk and self.instance.code != code:
            raise forms.ValidationError("شناسه کانال پس از ایجاد ثابت است.")
        return code


@platform_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def desk(request, pk=None):
    instance = get_object_or_404(MarketingChannel.objects.select_for_update(), pk=pk) if pk else None
    form = ChannelForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("platform_admin:marketing_channels")
    channels = MarketingChannel.objects.annotate(
        campaign_count=Count("campaigns"),
        planned_budget=Sum("campaigns__budget_toman"),
        active_count=Count("campaigns", filter=Q(campaigns__status="active")),
    )
    return render(request, "platform_admin/marketing_channels.html", {
        "form": form, "instance": instance,
        "page": Paginator(channels, 25).get_page(request.GET.get("page")),
        "unmapped": MarketingCampaign.objects.filter(channel_ref__isnull=True).count(),
    })
