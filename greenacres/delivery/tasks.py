"""Background job for Loading Briefs. Approved in ``maintenance.jobs``."""

from celery import shared_task


def _remind(due):
    """One notice per load, replaced when what it says is out of date."""
    from django.contrib.contenttypes.models import ContentType
    from inventory.models import TruckLoad
    from notifications.models import Notification
    from notifications.services import NotificationService

    category = "loading_brief_due"
    kind = ContentType.objects.get_for_model(TruckLoad)
    current = {item.load.pk: item for item in due}
    for notice in Notification.objects.filter(category=category, dismissed=False):
        item = current.get(notice.object_id)
        if item is None or item.message != notice.message:
            notice.dismiss()
        else:
            current.pop(notice.object_id)
    for item in current.values():
        # Dismissing a notice settles it, until something about it changes.
        if not Notification.objects.filter(
            category=category,
            content_type=kind,
            object_id=item.load.pk,
            message=item.message,
        ).exists():
            NotificationService.create(
                item.message, "warning", category, context_object=item.load
            )


@shared_task(name="delivery.tasks.loading_briefs_due", time_limit=600)
def loading_briefs_due():
    """Remind staff about Loading Briefs that are due, or send them.

    Automatic sending covers a driver's first brief for a load. If the trailer plan
    changes afterwards, staff are reminded instead, so a driver never gets a string of
    updates nobody looked at.
    """
    from delivery.models import LoadingBriefSettings
    from delivery.services.loading_brief import (
        due_briefs,
        latest_brief_id,
        load_label,
        send_brief,
    )
    from notifications.compose import ComposeError

    due = due_briefs()
    sent, failed, left = [], [], due
    if LoadingBriefSettings.current().mode == LoadingBriefSettings.Mode.AUTO:
        left = []
        for item in due:
            if item.problem or item.state != "none":
                left.append(item)
                continue
            try:
                results = send_brief(
                    item.load,
                    actor=None,
                    after=latest_brief_id(item.load),
                    automatic=True,
                )
                problem = next((r.message for r in results if not r.accepted), "")
            except ComposeError as error:
                problem = str(error)
            except Exception as error:  # one load must not stop the others
                problem = f"{type(error).__name__}: {error}"
            if problem:
                failed.append(f"{load_label(item.load)}: {problem}")
                left.append(item)
            else:
                sent.append(load_label(item.load))
    _remind(left)
    summary = f"Sent {len(sent)}; {len(left)} need someone."
    if failed:
        raise RuntimeError(f"{summary} Not sent: {' | '.join(failed)}")
    return summary
