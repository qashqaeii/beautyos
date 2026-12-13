from django.urls import path

from apps.staff import views, guest_views, guest_finance_views

app_name = "staff"

urlpatterns = [
    path("", views.staff_list, name="list"),
    path("guests/", guest_views.guests, name="guests"),
    path("guests/finance/", guest_finance_views.guest_finances, name="guest_finances"),
    path("activate-owner/", views.owner_profile_activate, name="activate_owner"),
    path("add/", views.staff_create, name="create"),
    path("<int:pk>/", views.staff_detail, name="detail"),
    path("<int:pk>/edit/", views.staff_edit, name="edit"),
    path("<int:pk>/hours/", views.staff_hours, name="hours"),
    path("<int:pk>/time-off/", views.staff_time_off, name="time_off"),
]
