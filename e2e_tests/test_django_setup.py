"""Simple test to verify Django settings load properly."""
import pytest

pytest.importorskip("django", reason="Django is required for Django integration tests")


@pytest.mark.django_db
def test_django_settings():
    """Test that Django settings are loaded."""
    from django.conf import settings
    assert settings.DEBUG is not None
    print(f"Settings module: greenacres.settings")
    print(f"DEBUG={settings.DEBUG}")
