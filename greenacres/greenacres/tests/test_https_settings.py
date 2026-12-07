from greenacres import settings
from greenacres.settings import _https_security_settings


def test_gaga_local_hostname_is_allowed():
    """The production Pi is named "gaga", so Avahi advertises gaga.local."""
    assert "gaga.local" in settings.ALLOWED_HOSTS


def test_gaga_local_is_a_trusted_csrf_origin_over_http_and_https():
    origins = settings.CSRF_TRUSTED_ORIGINS

    assert "http://gaga.local" in origins
    assert "https://gaga.local" in origins


def test_https_settings_are_opt_in():
    assert _https_security_settings(False) == {}


def test_https_flag_enables_secure_cookies_and_proxy_header():
    result = _https_security_settings(True)

    assert result["SESSION_COOKIE_SECURE"] is True
    assert result["CSRF_COOKIE_SECURE"] is True
    assert result["SECURE_PROXY_SSL_HEADER"] == ("HTTP_X_FORWARDED_PROTO", "https")


def test_https_flag_does_not_enable_hsts():
    """HSTS would lock a phone out if the certificate expires or the CA is lost."""
    assert not any("HSTS" in key for key in _https_security_settings(True))
