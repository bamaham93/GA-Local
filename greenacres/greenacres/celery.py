"""Celery application for the greenacres project."""

import os

from celery import Celery

# Tell Celery which Django settings module to use.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "greenacres.settings")

app = Celery("greenacres")

# Read Celery configuration from Django settings using the CELERY_ namespace.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Discover tasks in all installed Django apps.
app.autodiscover_tasks()
