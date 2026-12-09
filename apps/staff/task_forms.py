from django import forms
from apps.core.widgets import JalaliDateWidget
from apps.staff.models import SpecialistTask


class SpecialistTaskForm(forms.ModelForm):
    class Meta:
        model = SpecialistTask
        fields = ["title", "kind", "priority", "due_date", "reminder_time", "description"]
        labels = {"title": "عنوان وظیفه", "kind": "نوع وظیفه", "priority": "اولویت", "due_date": "تاریخ سررسید", "reminder_time": "ساعت یادآوری", "description": "توضیحات"}
        widgets = {
            "title": forms.TextInput(attrs={"class": "input-field", "placeholder": "عنوان وظیفه را وارد کنید"}),
            "kind": forms.Select(attrs={"class": "input-field"}),
            "priority": forms.Select(attrs={"class": "input-field"}),
            "due_date": JalaliDateWidget(attrs={"class": "input-field", "placeholder": "انتخاب تاریخ", "portal_target": "#st-dialog"}),
            "reminder_time": forms.TimeInput(format="%H:%M", attrs={"class": "input-field", "type": "time", "dir": "ltr"}),
            "description": forms.Textarea(attrs={"class": "input-field", "rows": 3, "placeholder": "جزئیات اختیاری"}),
        }

    def clean(self):
        data = super().clean()
        if data.get("reminder_time") and not data.get("due_date"):
            self.add_error("due_date", "برای تعیین ساعت، تاریخ سررسید را انتخاب کنید.")
        return data
