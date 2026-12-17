from django import forms

from apps.core.forms import PersianModelForm
from apps.portfolio.models import PortfolioItem


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        if len(files) > 12:
            raise forms.ValidationError("در هر نوبت حداکثر ۱۲ تصویر انتخاب کنید.")
        cleaned = [super(MultipleImageField, self).clean(file) for file in files]
        for image in cleaned:
            if image.size > 10 * 1024 * 1024:
                raise forms.ValidationError("حجم هر تصویر نباید بیشتر از ۱۰ مگابایت باشد.")
            if image.image.format not in ("JPEG", "PNG", "WEBP"):
                raise forms.ValidationError("فقط تصاویر JPG، PNG و WebP مجاز هستند.")
            if image.image.width * image.image.height > 25000000:
                raise forms.ValidationError("ابعاد یکی از تصاویر بیش از حد بزرگ است.")
        return cleaned


class PortfolioItemForm(PersianModelForm):
    additional_images = MultipleImageField(label="تصاویر بیشتر برای همین خدمت", required=False,
        widget=MultipleImageInput(attrs={"accept": "image/jpeg,image/png,image/webp", "class": "input-field"}))
    image = forms.ImageField(label="تصویر نمونه‌کار", required=False, widget=forms.FileInput(attrs={"accept":"image/jpeg,image/png,image/webp", "class":"input-field"}))

    class Meta:
        model = PortfolioItem
        fields = ["title", "description", "image", "category", "service", "sort_order", "is_folder_cover", "is_published"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "input-field"}),
            "description": forms.Textarea(attrs={"class": "input-field", "rows": 2}),
            "category": forms.TextInput(attrs={"class": "input-field"}),
            "service": forms.Select(attrs={"class": "input-field"}),
            "sort_order": forms.NumberInput(attrs={"class": "input-field"}),
            "is_folder_cover": forms.CheckboxInput(attrs={"class": "rounded"}),
            "is_published": forms.CheckboxInput(attrs={"class": "rounded"}),
        }

    def __init__(self, *args, salon=None, **kwargs):
        super().__init__(*args, **kwargs)
        labels = {"title":"عنوان نمونه‌کار","description":"توضیحات","category":"دسته‌بندی","service":"خدمت مرتبط","sort_order":"ترتیب نمایش","is_folder_cover":"استفاده به‌عنوان کاور پوشه خدمت","is_published":"انتشار در گالری عمومی"}
        for key, label in labels.items():
            self.fields[key].label = label
        self.fields["service"].empty_label = "بدون خدمت مرتبط"
        if not self.is_bound and not self.instance.image:
            self.initial["is_published"] = False
        if salon:
            from apps.services.models import Service

            self.fields["service"].queryset = Service.scoped(salon).filter(is_deleted=False)
            self.fields["service"].required = False

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and hasattr(image, "image"):
            if image.size > 10 * 1024 * 1024:
                raise forms.ValidationError("حجم تصویر نباید بیشتر از ۱۰ مگابایت باشد.")
            if image.image.format not in ("JPEG", "PNG", "WEBP"):
                raise forms.ValidationError("فرمت تصویر باید JPG، PNG یا WebP باشد.")
            if image.image.width * image.image.height > 25000000:
                raise forms.ValidationError("ابعاد تصویر بیش از حد بزرگ است.")
        return image

    def clean(self):
        cleaned = super().clean()
        image = cleaned.get("image")
        if not image and cleaned.get("additional_images") and not self.instance.pk:
            self.add_error("image", "برای ایجاد نمونه‌کار، ابتدا تصویر اصلی را انتخاب کنید.")
        if cleaned.get("is_folder_cover") and not cleaned.get("service"):
            self.add_error("service", "برای انتخاب کاور پوشه، یک خدمت مرتبط انتخاب کنید.")
        if cleaned.get("is_folder_cover") and not cleaned.get("is_published"):
            self.add_error("is_folder_cover", "کاور پوشه باید منتشرشده باشد.")
        if cleaned.get("is_published") and (not image or (not hasattr(image, "image") and not image.storage.exists(image.name))):
            self.add_error("image", "برای انتشار نمونه‌کار، تصویر الزامی است.")
        return cleaned
