import pytest
from django import forms
from apps.customers.models import Customer
from apps.loyalty.customer_picker import configure_picker


@pytest.mark.django_db
def test_picker_preserves_choice_validation_without_rendering_all_customers(salon,salon_b):
    a=Customer.objects.create(salon=salon,full_name="مشتری اول",phone="+989121100111")
    b=Customer.objects.create(salon=salon,full_name="مشتری دوم",phone="+989121100112")
    foreign=Customer.objects.create(salon=salon_b,full_name="خارجی",phone="+989121100113")
    class Form(forms.Form):
        customer=forms.ModelChoiceField(queryset=Customer.scoped(salon))
    form=Form({"customer":a.pk})
    configure_picker(form,"customer","/search/")
    assert form.is_valid() and form.cleaned_data["customer"]==a
    html=str(form["customer"])
    assert a.full_name in html and b.full_name not in html
    invalid=Form({"customer":foreign.pk})
    configure_picker(invalid,"customer","/search/")
    assert not invalid.is_valid()
