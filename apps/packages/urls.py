from django.urls import path

from apps.packages import views

app_name = "packages"

urlpatterns = [
    path("", views.package_list, name="list"),
    path("new/", views.package_create, name="create"),
    path("sell/", views.sell, name="sell"),
    path("<int:pk>/", views.package_detail, name="detail"),
    path("<int:pk>/edit/", views.package_edit, name="edit"),
    path("<int:pk>/status/", views.package_set_active, name="set_active"),
    path("sessions/<int:appointment_id>/use/", views.use_session, name="use_session"),
]
