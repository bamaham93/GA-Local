# Load the Celery application so that @shared_task decorators work correctly
# and the app is always available when Django starts.
from .celery import app as celery_app  # noqa: F401

__all__ = ["celery_app"]
