"""Where the scraped website listings are kept between requests.

By default this is Django's default cache, which on production is a
per-process memory cache: a background job that fills it is invisible to the
web app.  Setting ``LISTINGS_CACHE_URL`` (production: the local Redis) adds a
``listings`` cache that the web app and the Celery worker share, so the
``refresh_website_listings`` job actually helps.

A cache outage must never break the Website Tools pages, so read and write
errors are logged and treated as an empty cache; the pages then scrape the
site themselves, as they always have.
"""

import logging

from django.conf import settings
from django.core.cache import cache, caches

logger = logging.getLogger(__name__)

DATA_KEY = "website_data"
FETCHED_AT_KEY = "website_data_fetched_at"

#: How long a scheduled refresh stays valid.  Long enough to survive until the
#: next nightly run with time to spare; the pages show when it was fetched.
LISTINGS_REFRESH_TIMEOUT = 60 * 60 * 26


def listings_cache():
    if "listings" in getattr(settings, "CACHES", {}):
        return caches["listings"]
    return cache


def get_listings():
    """Return ``(website_data, fetched_at)``, or ``(None, None)`` if absent."""
    try:
        store = listings_cache()
        return store.get(DATA_KEY), store.get(FETCHED_AT_KEY)
    except Exception as exc:
        logger.warning("Listings cache unavailable; scraping instead: %s", exc)
        return None, None


def store_listings(website_data, fetched_at, timeout):
    try:
        store = listings_cache()
        store.set(DATA_KEY, website_data, timeout=timeout)
        store.set(FETCHED_AT_KEY, fetched_at, timeout=timeout)
    except Exception as exc:
        logger.warning("Could not store website listings in the cache: %s", exc)
        return False
    return True
