from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class NotificationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "notifications"

    def ready(self):
        # Each app describes its own events in <app>/notification_events.py.
        autodiscover_modules("notification_events")
        # What each event can put in an email staff build.
        autodiscover_modules("email_content")
