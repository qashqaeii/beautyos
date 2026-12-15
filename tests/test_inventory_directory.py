import pytest
from django.urls import reverse
from apps.inventory.models import InventoryItem, StockMovement

@pytest.mark.django_db
def test_team_inventory_filters_and_global_totals(client,salon,owner_membership):
    client.force_login(owner_membership.user)
    wanted=InventoryItem.objects.create(salon=salon,name="پاكسازي",quantity=2,minimum_quantity=3,purchase_price_toman=100)
    InventoryItem.objects.create(salon=salon,name="رنگ",quantity=0)
    response=client.get(reverse("inventory:list"),{"q":"پاکسازی","stock":"low","view":"card"})
    assert response.status_code==200
    assert wanted in response.context["items"]
    assert response.context["totals"]["out"]>=1
    assert response.context["view"]=="card"
    assert client.get(reverse("inventory:history",args=[wanted.pk])).status_code==200
