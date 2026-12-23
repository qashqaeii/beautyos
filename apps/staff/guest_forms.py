from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone
from apps.core.utils.phone import normalize_iran_mobile
from apps.core.widgets import JalaliDateWidget
from apps.services.models import Service
from apps.staff.fields import HHmmTimeField
from apps.staff.models import GuestProvider, GuestVisit


class GuestForm(forms.ModelForm):
    class Meta:
        model = GuestProvider
        fields = ["name", "phone", "specialty", "services"]
        labels = {"name": "نام و نام خانوادگی", "phone": "موبایل (اختیاری)", "specialty": "تخصص", "services": "خدمات قابل ارائه"}
        widgets = {"services": forms.CheckboxSelectMultiple(attrs={"class": "luna-service-choices"})}

    def __init__(self, *args, salon, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["services"].queryset = Service.scoped(salon).filter(is_active=True, is_deleted=False)
        self.fields["services"].required = True
        for name in ("name", "phone", "specialty"):
            self.fields[name].widget.attrs["class"] = "input-field"

    def clean_phone(self):
        value = self.cleaned_data["phone"]
        try:
            return normalize_iran_mobile(value) if value else ""
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc


class GuestVisitForm(forms.Form):
    guest = forms.ModelChoiceField(queryset=GuestProvider.objects.none(), label="همکار مهمان")
    day = forms.DateField(label="تاریخ حضور", widget=JalaliDateWidget(attrs={"class": "input-field"}))
    start_time = HHmmTimeField(label="ساعت شروع")
    end_time = HHmmTimeField(label="ساعت پایان")
    mode = forms.ChoiceField(label="نوع همکاری", choices=GuestVisit.Mode.choices)
    amount = forms.IntegerField(label="درصد سهم مهمان یا مبلغ به تومان", min_value=0, max_value=2**63-1)

    def __init__(self, *args, salon, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["guest"].queryset = GuestProvider.scoped(salon).filter(is_active=True).filter(
            Q(specialist_link__isnull=True) |
            Q(specialist_link__salon_accepted_at__isnull=False,
              specialist_link__specialist_accepted_at__isnull=False,
              specialist_link__revoked_at__isnull=True)
        )
        self.fields["guest"].label_from_instance = lambda guest: guest.name
        for name in ("guest", "mode", "amount"):
            self.fields[name].widget.attrs["class"] = "input-field"

    def clean(self):
        data = super().clean()
        day, start, end = data.get("day"), data.get("start_time"), data.get("end_time")
        if day and day < timezone.localdate():
            self.add_error("day", "تاریخ حضور نباید در گذشته باشد.")
        if start and end and end <= start:
            self.add_error("end_time", "ساعت پایان باید بعد از شروع باشد.")
        amount = data.get("amount")
        if amount is not None:
            if data.get("mode") == "percent" and amount > 100:
                self.add_error("amount", "درصد باید بین صفر و صد باشد.")
            elif data.get("mode") in ("fixed", "rent") and amount <= 0:
                self.add_error("amount", "مبلغ توافق باید بیشتر از صفر باشد.")
        return data
