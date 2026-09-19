from django.urls import path

from . import views

app_name = "maintenance"

urlpatterns = [
    path(
        "database-backup/",
        views.email_database_backup,
        name="email_database_backup",
    ),
]
