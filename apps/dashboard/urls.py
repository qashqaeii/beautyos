from django.urls import path

from apps.dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("management/", views.management, name="management"),
    path("management/specialist-requests/", views.specialist_requests_review, name="specialist_requests_review"),
    path("my-workspace/services/requests/", views.specialist_requests, name="specialist_requests"),
    path("my-workspace/requests/", views.specialist_requests, name="specialist_requests_legacy"),
    path("specialists/", views.specialists, name="specialists"),
    path("my-workspace/", views.specialist_workspace, name="specialist_workspace"),
    path("my-workspace/<slug:section>/", views.specialist_section, name="specialist_section"),
]
