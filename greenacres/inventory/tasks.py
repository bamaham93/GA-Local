"""Background jobs for inventory tools.

Approved in ``maintenance.jobs.APPROVED_JOBS``, so it can be scheduled in the
Django admin and run from the staff "Scheduled jobs" page.
"""

from celery import shared_task


@shared_task(name="inventory.tasks.refresh_set_tag_audit", time_limit=900)
def refresh_set_tag_audit():
    """Refresh the Set Tag website and photo snapshots and save website prices.

    Never changes stock, sales or item links.  Fails the run when a website page
    could not be checked, so the run history shows it; a photo scan problem is
    reported in the result instead, since prices do not depend on it.
    """
    from inventory.services.set_tag_audit_refresh import refresh
    from inventory.set_tag_audit import PAGES
    from inventory.set_tag_models import SetTagAuditSnapshot

    priced = refresh()
    snapshots = {s.source: s.data for s in SetTagAuditSnapshot.objects.all()}

    def problem(source):
        data = snapshots.get(source, {})
        if data.get("complete"):
            return ""
        return f"{source}: {data.get('error') or 'not checked'}"

    prices = (
        "website prices were not saved"
        if priced is None
        else f"saved website prices on {priced} Set Tag items"
    )
    website = [p for p in (problem(name) for name in PAGES) if p]
    if website:
        raise RuntimeError(f"Set Tag website check incomplete ({'; '.join(website)}); {prices}.")
    photos = problem("photos")
    return f"Set Tag audit refreshed; {prices}." + (
        f" Photos were not checked ({photos})." if photos else ""
    )
