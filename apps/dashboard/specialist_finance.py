from django import forms
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Sum, F, Value, BigIntegerField
from django.db.models.functions import Coalesce
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from apps.staff.models import SpecialistPersonalAppointment, SpecialistPersonalPayment, SpecialistLocation
from apps.staff.personal_finance import record_payment


class PaymentForm(forms.Form):
    appointment = forms.ModelChoiceField(label="نوبت", queryset=SpecialistPersonalAppointment.objects.none())
    amount_toman = forms.IntegerField(label="مبلغ دریافتی (تومان)", min_value=1, max_value=10**12)
    note = forms.CharField(label="یادداشت", max_length=250, required=False)

    def __init__(self, rows, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["appointment"].queryset = rows.filter(remaining__gt=0)
        self.fields["appointment"].label_from_instance = lambda a: f"{a.customer.full_name} · {a.service.name} · {a.remaining:,} تومان"


def render_finance(request, profile):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    rows = SpecialistPersonalAppointment.objects.filter(user=request.user, is_cancelled=False).select_related("customer", "service", "location").annotate(
        paid=Coalesce(Sum("payments__amount_toman"), Value(0), output_field=BigIntegerField())
    ).annotate(remaining=F("price_toman")-F("paid"))
    locations = SpecialistLocation.objects.filter(user=request.user)
    selected = request.GET.get("location", "")
    location = next((item for item in locations if str(item.pk) == selected), None)
    if location:
        rows = rows.filter(location=location)
    else:
        selected = ""
    form = PaymentForm(rows, request.POST if request.method == "POST" else None)
    error = ""
    if request.method == "POST" and form.is_valid():
        try:
            data = form.cleaned_data
            record_payment(actor=request.user, appointment_id=data["appointment"].pk, amount_toman=data["amount_toman"], note=data["note"])
            return redirect(request.path + ("?location=" + selected if selected else ""))
        except ValidationError as exc:
            error = " ".join(exc.messages)
    payments = SpecialistPersonalPayment.objects.filter(appointment__in=rows.values("pk")).select_related("appointment__customer", "appointment__location")
    booked = rows.aggregate(total=Sum("price_toman"))["total"] or 0
    received = payments.aggregate(total=Sum("amount_toman"))["total"] or 0
    return render(request, "dashboard/specialist_personal_finance.html", {
        "specialist_layout": "layouts/independent_specialist.html" if profile is None else "layouts/app_shell.html", "profile": profile, "locations": locations, "selected": selected, "form": form, "error": error,
        "booked": booked, "received": received, "remaining": booked-received,
        "debts": Paginator(rows.filter(remaining__gt=0).order_by("start_at", "pk"), 12).get_page(request.GET.get("page")),
        "payments": Paginator(payments, 12).get_page(request.GET.get("receipts")),
    })
