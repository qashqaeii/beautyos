from django import forms

from apps.commissions.models import CommissionRule
from apps.core.fields import TomanAmountField
from apps.core.forms import PersianForm, PersianModelForm
from apps.staff.models import StaffProfile


class CommissionRuleForm(PersianModelForm):
    fixed_amount_toman = TomanAmountField(required=False, min_value=0, max_value=2**63-1, label="مبلغ ثابت پورسانت (تومان)")
    def __init__(self, *args, salon=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.salon = salon
        if salon:
            from apps.services.models import Service

            self.fields["staff"].queryset = StaffProfile.scoped(salon).filter(is_active=True)
            self.fields["service"].queryset = Service.scoped(salon).filter(is_active=True, is_deleted=False)
        self.fields["name"].label = "عنوان قانون"
        self.fields["name"].widget.attrs["autocomplete"] = "off"
        self.fields["name"].widget.attrs["placeholder"] = "مثلاً پورسانت خدمات رنگ و لایت"
        self.fields["staff"].empty_label = "همه متخصصان"
        self.fields["service"].empty_label = "همه خدمات"
        self.fields["percent"].label = "درصد سهم متخصص"
        self.fields["is_active"].label = "قانون فعال باشد"
        self.fields["is_active"].widget.attrs["role"] = "switch"
        self.fields["percent"].widget.attrs.update({"min": 0, "max": 100, "step": "0.01", "inputmode": "decimal"})
        for field in self.fields.values():
            if hasattr(field.widget, "attrs"):
                field.widget.attrs.setdefault("class", "input-field")

    def clean(self):
        cleaned = super().clean()
        percent, fixed = cleaned.get("percent"), cleaned.get("fixed_amount_toman")
        if not self.errors and (percent is None) == (fixed is None):
            raise forms.ValidationError("فقط یکی از درصد یا مبلغ ثابت را تعیین کنید.")
        staff, service = cleaned.get("staff"), cleaned.get("service")
        if staff and service and not staff.services.filter(pk=service.pk).exists():
            self.add_error("service", "این خدمت برای متخصص انتخاب‌شده تعریف نشده است.")
        if self.salon and cleaned.get("is_active") and not self.errors:
            if CommissionRule.scoped(self.salon).filter(staff=staff, service=service, is_active=True).exclude(pk=self.instance.pk).exists():
                raise forms.ValidationError("برای همین متخصص و خدمت، قانون فعال وجود دارد.")
        return cleaned

    class Meta:
        model = CommissionRule
        fields = ["name", "staff", "service", "percent", "fixed_amount_toman", "is_active"]


class SettlementForm(PersianForm):
    amount_toman = TomanAmountField(
        min_value=1,
        error_messages={
            "required": "مبلغ تسویه را وارد کنید.",
            "min_value": "مبلغ باید حداقل ۱ تومان باشد.",
            "invalid": "مبلغ نامعتبر است. فقط عدد تومان با جداکنندهٔ هزارگان وارد کنید.",
        },
    )
    note = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "input-field", "rows": 3}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["amount_toman"].label = "مبلغ تسویه"
        self.fields["note"].label = "توضیحات"
