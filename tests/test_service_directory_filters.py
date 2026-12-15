import pytest
from django.urls import reverse
from apps.services.models import Service, ServiceCategory

@pytest.mark.django_db
def test_service_directory_filters(client,salon,owner_membership):
    client.force_login(owner_membership.user)
    cat=ServiceCategory.objects.create(salon=salon,name="مراقبت پوست")
    wanted=Service.objects.create(salon=salon,name="پاكسازي",category=cat,price_toman=200,duration_minutes=30)
    Service.objects.create(salon=salon,name="ناخن",price_toman=100,is_active=False)
    response=client.get(reverse("services:list"),{"q":"پاکسازی پوست","state":"active","view":"table","category":cat.pk})
    assert response.status_code==200
    assert wanted in response.context["services"]
    assert all(s.is_active and s.category_id==cat.pk for s in response.context["services"])
    assert response.context["view"]=="table"
