from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render

from apps.staff import personal_directory as directory


class CustomerForm(forms.Form):
    full_name = forms.CharField(label="نام و نام خانوادگی", max_length=150)
    phone = forms.CharField(label="شماره تماس", max_length=20, required=False)
    notes = forms.CharField(label="یادداشت", required=False, max_length=4000, widget=forms.Textarea(attrs={"rows": 3}))


class ServiceForm(forms.Form):
    name = forms.CharField(label="نام خدمت", max_length=120)
    duration_minutes = forms.IntegerField(label="مدت خدمت (دقیقه)", min_value=1, max_value=1440)
    price_toman = forms.IntegerField(label="تعرفه (تومان)", min_value=0, max_value=10**12)


def _id(raw):
    if not raw:
        return None
    if not raw.isascii() or not raw.isdigit() or len(raw) > 18 or int(raw) < 1:
        raise ValidationError("شناسه نامعتبر است.")
    return int(raw)


def render_directory(request, profile, section):
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    customer = section == "personal-customers"
    rows = (directory.customers if customer else directory.services)(request.user)
    form_class = CustomerForm if customer else ServiceForm
    save = directory.save_customer if customer else directory.save_service
    title = "مشتریان شخصی" if customer else "خدمات شخصی"
    error = ""
    editing = None
    form = form_class()
    try:
        raw = request.POST.get("record_id") if request.method == "POST" else request.GET.get("edit")
        pk = _id(raw)
        if pk is not None:
            editing = rows.filter(pk=pk, is_active=True).first()
            if editing is None:
                raise PermissionDenied
        if request.method == "POST":
            action = request.POST.get("action")
            if action == "save":
                form = form_class(request.POST)
                if form.is_valid():
                    save(actor=request.user, pk=pk, **form.cleaned_data)
                    return redirect("independent_specialist_section" if profile is None else "dashboard:specialist_section", section=section)
            elif action == "deactivate" and editing:
                directory.deactivate(actor=request.user, kind="customer" if customer else "service", pk=pk)
                return redirect("independent_specialist_section" if profile is None else "dashboard:specialist_section", section=section)
            else:
                raise ValidationError("عملیات معتبر نیست.")
        elif editing:
            form = form_class(initial={key: getattr(editing, key) for key in form_class.base_fields})
    except ValidationError as exc:
        error = " ".join(exc.messages)
    q = request.GET.get("q", "").strip()[:100]
    rows = rows.filter(is_active=True)
    if q:
        rows = rows.filter(**{("full_name__icontains" if customer else "name__icontains"): q})
    return render(request, "dashboard/specialist_directory.html", {
        "specialist_layout": "layouts/independent_specialist.html" if profile is None else "layouts/app_shell.html", "profile": profile, "section": section, "title": title, "customer": customer,
        "page": Paginator(rows, 12).get_page(request.GET.get("page")), "q": q,
        "editing": editing, "form": form, "error": error,
    })
