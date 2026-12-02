from django.urls import path
from apps.platform_admin.auth_views import PlatformLoginView

from apps.platform_admin import views, subscription_views, department_views, sales_views, customer_success, feedback, saas_finance, platform_expenses, platform_refunds, platform_budget

app_name = "platform_admin"

urlpatterns = [
    path('finance/budget/', platform_budget.desk, name='platform_budget'),
    path('finance/refunds/', platform_refunds.desk, name='platform_refunds'),
    path('finance/expenses/', platform_expenses.desk, name='platform_expenses'),
    path('finance/expenses/<int:pk>/void/', platform_expenses.void_expense, name='platform_expense_void'),
    path('finance/dashboard/', saas_finance.dashboard, name='saas_finance'),
    path('customers/feedback/', feedback.feedback_desk, name='customer_feedback'),
    path('customers/feedback/<int:pk>/status/', feedback.feedback_status, name='feedback_status'),
    path('customers/tasks/', customer_success.tasks, name='success_tasks'),
    path('customers/tasks/<int:pk>/complete/', customer_success.complete_task, name='success_task_complete'),
    path('customers/success/', customer_success.dashboard, name='customer_success'),
    path('sales/dashboard/', sales_views.sales_dashboard, name='sales_dashboard'),
    path('sales/board/', sales_views.sales_board, name='sales_board'),
    path('sales/calendar/', sales_views.sales_calendar, name='sales_calendar'),
    path('sales/<int:pk>/move/', sales_views.sales_move, name='sales_move'),
    path('sales/', sales_views.sales_list, name='sales_list'),
    path('sales/new/', sales_views.sales_edit, name='sales_new'),
    path('sales/<int:pk>/', sales_views.sales_edit, name='sales_edit'),
    path("login/", PlatformLoginView.as_view(), name="login"),
    path("", views.overview, name="overview"),
    path("departments/<slug:slug>/", department_views.department, name="department"),
    path("marketing/utm/", department_views.utm_builder, name="utm_builder"),
    path("salons/", views.salons, name="salons"),
    path("subscriptions/", subscription_views.subscriptions, name="subscriptions"),
    path("subscriptions/<int:subscription_id>/correct/", subscription_views.correct_subscription_status, name="subscription_correct"),
    path("salons/<uuid:salon_id>/", views.salon_detail, name="salon_detail"),
    path("salons/<uuid:salon_id>/status/", views.salon_status, name="salon_status"),
    path("users/", views.users, name="users"),
    path("users/<int:user_id>/", views.user_detail, name="user_detail"),
    path("users/<int:user_id>/status/", views.user_status, name="user_status"),
    path("reports/", views.reports, name="reports"),
    path("support/", views.support_tickets, name="support"),
    path("support/<int:ticket_id>/", views.ticket_detail, name="ticket_detail"),
    path("support/<int:ticket_id>/reply/", views.ticket_reply, name="ticket_reply"),
    path("inquiries/", views.public_inquiries, name="inquiries"),
    path("inquiries/<int:inquiry_id>/", views.public_inquiry_detail, name="inquiry_detail"),
    path("articles/", views.articles, name="articles"),
    path("articles/new/", views.article_edit, name="article_new"),
    path("articles/<int:article_id>/", views.article_edit, name="article_edit"),
    path("audit/", views.audit, name="audit"),
    path("system/", views.system, name="system"),
]
