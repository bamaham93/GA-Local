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
def test_refresh_stores_listings_where_the_web_app_reads_them(settings):
    from django.core.cache import cache
    from webtools.listings_cache import get_listings

    cache.clear()
    data = {"standard": [{"serial": "A1"}], "clearance": []}
    with (
        patch.object(tasks, "get_website_listings", return_value=data),
        patch.object(tasks, "save_shed_listing_prices", return_value=1) as prices,
    ):
        message = tasks.refresh_website_listings.run()
    stored, fetched_at = get_listings()
    assert stored == data
    assert fetched_at is not None
    assert "1 standard" in message
    prices.assert_called_once_with(data)
    assert "prices on 1 sheds" in message


@pytest.mark.fast
def test_refresh_keeps_listings_when_saving_prices_fails(settings):
    from django.core.cache import cache
    from webtools.listings_cache import get_listings

    cache.clear()
    data = {"standard": [{"serial": "A1"}], "clearance": []}
    with (
        patch.object(tasks, "get_website_listings", return_value=data),
        patch.object(
            tasks, "save_shed_listing_prices", side_effect=ValueError("bad row")
        ),
    ):
        message = tasks.refresh_website_listings.run()
    stored, _ = get_listings()
    assert stored == data
    assert "prices on no sheds" in message


@pytest.mark.fast
def test_refresh_refuses_to_store_an_empty_scrape():
    with (
        patch.object(
            tasks,
            "get_website_listings",
            return_value={"standard": [], "clearance": []},
        ),
        patch.object(tasks, "store_listings") as store,
        pytest.raises(RuntimeError, match="No website listings"),
    ):
        tasks.refresh_website_listings.run()
    store.assert_not_called()


@pytest.mark.fast
def test_listings_cache_outage_reads_as_empty_and_never_raises():
    from webtools import listings_cache

    broken = Mock()
    broken.get.side_effect = ConnectionError("redis down")
    broken.set.side_effect = ConnectionError("redis down")
    with patch.object(listings_cache, "listings_cache", return_value=broken):
        assert listings_cache.get_listings() == (None, None)
        assert listings_cache.store_listings({}, None, 60) is False


@pytest.mark.fast
def test_listings_cache_uses_shared_cache_when_configured(settings):
    from django.core.cache import cache
    from webtools import listings_cache

    assert listings_cache.listings_cache() is cache
    settings.CACHES = {
        **settings.CACHES,
        "listings": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "shared-listings-test",
        },
    }
    assert listings_cache.listings_cache() is not cache
