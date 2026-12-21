from django.urls import path

from . import platform_dashboard as views


app_name = "platform_dashboard"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("businesses/", views.businesses, name="businesses"),
    path("businesses/<int:business_id>/", views.business_detail, name="business-detail"),
    path("users/", views.users, name="users"),
    path("audit/", views.audit_history, name="audit"),
]
