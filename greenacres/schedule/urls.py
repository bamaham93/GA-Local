# greenacres/schedule/urls.py

from django.urls import path
from . import views

app_name = "schedule"

urlpatterns = [
    # Main calendar views
    path("", views.month_view, name="month"),
    path("agenda/", views.agenda_view, name="agenda"),

    # HTMX / modal fragments
    path("event/<int:pk>/", views.event_detail_fragment, name="event_detail"),
    path("event/<int:pk>/edit/", views.event_edit_fragment, name="event_edit"),

    # Writes (staff-only via require_staff in the view)
    path("event/<int:pk>/update/", views.event_update, name="event_update"),
    path("event/create/", views.event_create, name="event_create"),
]
