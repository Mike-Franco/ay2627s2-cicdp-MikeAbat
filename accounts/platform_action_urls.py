from django.urls import path

from . import platform_action_views


app_name = "platform_actions"

urlpatterns = [
    path("<str:kind>/<int:target_id>/<str:action>/", platform_action_views.confirm_status, name="confirm"),
    path("events/<int:event_id>/", platform_action_views.status_receipt, name="receipt"),
]
