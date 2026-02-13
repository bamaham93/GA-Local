"""URL configuration for notifications app."""
from django.urls import path
from . import views

app_name = "notifications"

urlpatterns = [
    path("api/", views.get_notifications, name="get_notifications"),
    path("<int:notification_id>/dismiss/", views.dismiss_notification, name="dismiss"),
]
