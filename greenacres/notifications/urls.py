"""URL configuration for notifications app."""

from django.urls import path

from . import email_views, views

app_name = "notifications"

urlpatterns = [
    path("api/", views.get_notifications, name="get_notifications"),
    path("<int:notification_id>/dismiss/", views.dismiss_notification, name="dismiss"),
    path("emails/", email_views.emails, name="emails"),
    path("emails/new/", email_views.email_create, name="email_create"),
    path("emails/<int:pk>/", email_views.email_edit, name="email_edit"),
    path("emails/<int:pk>/save/", email_views.email_save, name="email_save"),
    path("emails/<int:pk>/preview/", email_views.email_preview, name="email_preview"),
    path("emails/<int:pk>/test/", email_views.email_test, name="email_test"),
    path("emails/<int:pk>/delete/", email_views.email_delete, name="email_delete"),
    path("people/", email_views.people, name="people"),
    path("people/new/", email_views.person_edit, name="person_create"),
    path("people/<int:pk>/", email_views.person_edit, name="person_edit"),
    path("people/categories/new/", email_views.category_create, name="category_create"),
    path("loading-brief-settings/", email_views.brief_settings, name="brief_settings"),
]
