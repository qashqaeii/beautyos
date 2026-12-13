from django.urls import path

from apps.salons import views_settings, views_upgrade

app_name = "salons_settings"

urlpatterns = [
    path("", views_settings.salon_settings, name="home"),
    path("upgrade/", views_upgrade.upgrade, name="upgrade"),
    path("booking-qr/", views_settings.booking_qr, name="booking_qr"),
]
