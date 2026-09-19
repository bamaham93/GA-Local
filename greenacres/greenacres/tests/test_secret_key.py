import pytest
from django.core.exceptions import ImproperlyConfigured

from greenacres.settings import INSECURE_DEVELOPMENT_SECRET_KEY, _resolve_secret_key


def test_environment_key_is_used(monkeypatch):
    monkeypatch.setenv("DJANGO_SECRET_KEY", "  a-real-production-key  ")

    assert _resolve_secret_key(debug=False) == "a-real-production-key"


def test_debug_falls_back_to_the_development_key(monkeypatch):
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)

    assert _resolve_secret_key(debug=True) == INSECURE_DEVELOPMENT_SECRET_KEY


def test_production_without_a_key_refuses_to_start(monkeypatch):
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)

    with pytest.raises(ImproperlyConfigured):
        _resolve_secret_key(debug=False)


def test_blank_environment_key_counts_as_unset(monkeypatch):
    """An empty assignment in the env file must not silently pass."""
    monkeypatch.setenv("DJANGO_SECRET_KEY", "   ")

    with pytest.raises(ImproperlyConfigured):
        _resolve_secret_key(debug=False)
