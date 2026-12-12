from django import forms
from django.utils import timezone
from apps.core.widgets import JalaliDateWidget
from apps.staff.models import SpecialistRequest


class SpecialistRequestForm(forms.Form):
    kind = forms.ChoiceField(label="نوع درخواست", choices=SpecialistRequest.Kind.choices, widget=forms.Select(attrs={"class": "input-field"}))
    description = forms.CharField(label="توضیحات درخواست", max_length=1000, widget=forms.Textarea(attrs={"class": "input-field", "rows": 3}))
    start_date = forms.DateField(label="تاریخ شروع", required=False, widget=JalaliDateWidget(attrs={"class": "input-field", "portal_target": "#sr-dialog", "request_time_field": "start_time"}))
    end_date = forms.DateField(label="تاریخ پایان", required=False, widget=JalaliDateWidget(attrs={"class": "input-field", "portal_target": "#sr-dialog", "request_time_field": "end_time"}))

    start_time = forms.TimeField(label="ساعت شروع (اختیاری)", required=False, widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "class": "input-field", "step": "60"}))
    end_time = forms.TimeField(label="ساعت پایان (اختیاری)", required=False, widget=forms.TimeInput(format="%H:%M", attrs={"type": "time", "class": "input-field", "step": "60"}))

    def clean(self):
        data = super().clean()
        start, end = data.get("start_date"), data.get("end_date")
        if data.get("kind") == SpecialistRequest.Kind.LEAVE:
            if not start or not end:
                raise forms.ValidationError("تاریخ شروع و پایان مرخصی الزامی است.")
            if start < timezone.localdate():
                raise forms.ValidationError("تاریخ شروع نباید در گذشته باشد.")
        if start and end and end < start:
            raise forms.ValidationError("تاریخ پایان باید بعد از تاریخ شروع یا برابر آن باشد.")
        start_time, end_time = data.get("start_time"), data.get("end_time")
        if data.get("kind") not in (SpecialistRequest.Kind.LEAVE, SpecialistRequest.Kind.SHIFT):
            data.update(start_time=None, end_time=None)
        elif start_time is not None or end_time is not None:
            if not start or not end or start_time is None or end_time is None:
                raise forms.ValidationError("برای درخواست ساعتی، هر دو تاریخ و ساعت را وارد کنید.")
            if start == end and end_time <= start_time:
                raise forms.ValidationError("ساعت پایان باید بعد از ساعت شروع باشد.")
        return data


class SpecialistReviewForm(forms.Form):
    request_id = forms.IntegerField(min_value=1, max_value=9223372036854775807)
    decision = forms.ChoiceField(choices=[(SpecialistRequest.Status.APPROVED, "تأیید"), (SpecialistRequest.Status.REJECTED, "رد")])
    review_note = forms.CharField(required=False, max_length=500)
