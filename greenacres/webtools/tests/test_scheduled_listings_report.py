from unittest.mock import Mock, patch

import pytest
from webtools import tasks


@pytest.mark.fast
def test_scheduled_report_fetches_fresh_listings_and_uses_shared_email(monkeypatch):
    monkeypatch.setenv("CROSSCUT_LISTINGS_REPORT_RECIPIENT", "reports@example.com")
    listing = {"serial": "EXAMPLE", "description": "Shed"}
    sender = {
        "configured": True,
        "from_email": "shared@example.com",
        "smtp_username": "shared@example.com",
        "smtp_password": "fixture-only",
    }
    inventory = Mock()
    inventory.count.return_value = 0

    with (
        patch.object(tasks, "resolve_operational_smtp_sender", return_value=sender),
        patch.object(
            tasks,
            "get_website_listings",
            return_value={"standard": [listing], "clearance": []},
        ) as fetch,
        patch.object(tasks, "get_inventory", return_value=inventory),
        patch.object(tasks, "SerialAlias"),
        patch.object(tasks, "compare_shed_lists", return_value=([listing], [], [])),
        patch.object(
            tasks, "send_operational_email", return_value=(True, 1, "", {})
        ) as send,
    ):
        tasks.email_listings_report.run()

    fetch.assert_called_once_with()
    assert send.call_args.kwargs["recipient"] == "reports@example.com"
    assert "EXAMPLE" in send.call_args.kwargs["body"]


@pytest.mark.fast
def test_scheduled_report_requires_explicit_recipient(monkeypatch):
    monkeypatch.delenv("CROSSCUT_LISTINGS_REPORT_RECIPIENT", raising=False)
    with (
        patch.object(tasks, "get_website_listings") as fetch,
        patch.object(tasks, "send_operational_email") as send,
        pytest.raises(RuntimeError, match="recipient is not configured"),
    ):
        tasks.email_listings_report.run()
    fetch.assert_not_called()
    send.assert_not_called()


@pytest.mark.fast
def test_scheduler_ignores_legacy_tasks_and_forces_report_queue():
    from webtools.periodic_scheduler import DatabaseScheduler, ReportDatabaseScheduler

    report = Mock(task="webtools.tasks.email_listings_report")
    report.options = {"queue": "other"}
    backup = Mock(task="maintenance.tasks.backup_sqlite_db")
    with patch.object(
        DatabaseScheduler,
        "all_as_schedule",
        return_value={"report": report, "backup": backup},
    ):
        assert ReportDatabaseScheduler.all_as_schedule(
            object.__new__(ReportDatabaseScheduler)
        ) == {"report": report}
    assert report.options["queue"] == "crosscut-reports"
