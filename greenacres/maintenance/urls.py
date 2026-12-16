from django.urls import path

from . import views

app_name = "maintenance"

urlpatterns = [
    path(
        "database-backup/",
        views.email_database_backup,
        name="email_database_backup",
    ),
    path("jobs/", views.scheduled_jobs, name="scheduled_jobs"),
    path("jobs/run/", views.run_scheduled_job, name="run_scheduled_job"),
]
