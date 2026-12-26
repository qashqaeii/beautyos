from django.urls import path

from apps.dashboard import bridal, receptionist_workspace, views, reception_leads, reception_assistant, reception_operations, solo_insights_views

from apps.dashboard.support_employment import manage_support, directory

app_name = "dashboard"

urlpatterns = [
    path("management/bridal/", bridal.workspace, name="bridal"),
    path("management/bridal/<int:pk>/service-plan/<int:plan_id>/reopen/", bridal.reopen_cancelled_service_plan, name="bridal_reopen_cancelled_service_plan"),
    path("management/bridal/<int:pk>/service-plan/<int:plan_id>/cancel/", bridal.cancel_confirmed_service, name="bridal_cancel_confirmed_service"),
    path("management/bridal/<int:pk>/service-plan/<int:plan_id>/update/", bridal.update_service_plan, name="bridal_update_service_plan"),
    path("management/bridal/<int:pk>/service-plan/<int:plan_id>/confirm/", bridal.confirm_service_plan, name="bridal_confirm_service_plan"),
    path("management/bridal/<int:pk>/service-plan/<int:plan_id>/remove/", bridal.remove_service_plan, name="bridal_remove_service_plan"),
    path("management/bridal/<int:pk>/service-plan/", bridal.add_service_plan, name="bridal_add_service_plan"),
    path("management/bridal/<int:pk>/receive-payment/", bridal.receive_payment, name="bridal_receive_payment"),
    path("management/bridal/<int:pk>/attach-receipt/", bridal.attach_receipt, name="bridal_attach_receipt"),
    path("management/support/", directory, name="support_directory"),
    path("management/support/<int:pk>/", manage_support, name="support_manage"),
    path("", views.home, name="home"),
    path("business-insights/", solo_insights_views.solo_insights, name="solo_insights"),
    path("reception-customer-preview/", receptionist_workspace.customer_preview_fragment, name="reception_customer_preview"),
    path("reception-operations/", reception_operations.operations, name="reception_operations"),
    path("reception-checklist/", reception_assistant.save_checklist, name="reception_checklist"),
    path("reception-leads/", reception_leads.leads, name="reception_leads"),
    path("management/", views.management, name="management"),
    path("management/specialist-requests/", views.specialist_requests_review, name="specialist_requests_review"),
    path("my-workspace/services/requests/", views.specialist_requests, name="specialist_requests"),
    path("my-workspace/requests/", views.specialist_requests, name="specialist_requests_legacy"),
    path("specialists/", views.specialists, name="specialists"),
    path("my-workspace/", views.specialist_workspace, name="specialist_workspace"),
    path("my-workspace/<slug:section>/", views.specialist_section, name="specialist_section"),
]
