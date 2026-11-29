from django.urls import path

from apps.commissions import views

app_name = "commissions"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("rules/", views.rules_list, name="rules"),
    path("rules/new/", views.rule_create, name="rule_create"),
    path("rules/<int:pk>/edit/", views.rule_edit, name="rule_edit"),
    path("rules/<int:pk>/duplicate/", views.rule_duplicate, name="rule_duplicate"),
    path("rules/<int:pk>/toggle/", views.rule_toggle, name="rule_toggle"),
    path("settle/<int:staff_id>/", views.settle_staff, name="settle"),
]
