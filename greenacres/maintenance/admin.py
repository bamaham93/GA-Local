"""
Admin registrations for the maintenance app.

The django-celery-beat package registers its own models
(PeriodicTask, CrontabSchedule, IntervalSchedule, etc.) automatically in
Django admin.  No additional registration is required here.

To schedule the ``backup_sqlite_db`` task:

1. Open Django admin → Periodic Tasks → Add Periodic Task.
2. Set **Name** to something descriptive, e.g. "Daily SQLite backup".
3. Set **Task (registered)** to ``maintenance.tasks.backup_sqlite_db``.
4. Choose or create a schedule (e.g. Crontab: ``0 3 * * *`` for 03:00 UTC).
5. Enable the task and save.
"""
