from io import StringIO
from unittest.mock import Mock, patch

import pytest
from django.core.management import call_command

from maintenance.discovery import (
    build_service_info,
    get_discovery_metadata,
    get_local_ip_address,
)


@pytest.mark.django_db
def test_get_discovery_metadata_uses_crosscut_settings(settings):
    settings.BUILD_NUMBER = "264001"
    settings.CROSSCUT_DISCOVERY_APP = "CrossCut"
    settings.CROSSCUT_DISCOVERY_ENV = "production"
    settings.CROSSCUT_DISCOVERY_HEALTH_PATH = "/api/health/"

    assert get_discovery_metadata() == {
        "app": "CrossCut",
        "env": "production",
        "version": "264001",
        "health_path": "/api/health/",
    }


@pytest.mark.django_db
def test_build_service_info_contains_recommended_service_metadata(settings):
    settings.BUILD_NUMBER = "264001"
    settings.CROSSCUT_DISCOVERY_APP = "CrossCut"
    settings.CROSSCUT_DISCOVERY_ENV = "production"
    settings.CROSSCUT_DISCOVERY_HEALTH_PATH = "/api/health/"
    settings.CROSSCUT_DISCOVERY_SERVICE_NAME = "CrossCut"
    settings.CROSSCUT_DISCOVERY_SERVICE_TYPE = "_crosscut._tcp.local."
    settings.CROSSCUT_DISCOVERY_PORT = 9000

    info = build_service_info(host="192.168.1.25")

    assert info.type == "_crosscut._tcp.local."
    assert info.name == "CrossCut._crosscut._tcp.local."
    assert info.port == 9000
    assert info.parsed_addresses() == ["192.168.1.25"]
    assert info.properties[b"app"] == b"CrossCut"
    assert info.properties[b"env"] == b"production"
    assert info.properties[b"version"] == b"264001"
    assert info.properties[b"health_path"] == b"/api/health/"


@pytest.mark.django_db
def test_build_service_info_rejects_invalid_host(settings):
    settings.CROSSCUT_DISCOVERY_SERVICE_NAME = "CrossCut"
    settings.CROSSCUT_DISCOVERY_SERVICE_TYPE = "_crosscut._tcp.local."
    settings.CROSSCUT_DISCOVERY_PORT = 8000

    with pytest.raises(ValueError):
        build_service_info(host="not-an-ip-address")


@patch("maintenance.discovery.socket.gethostbyname_ex")
@patch("maintenance.discovery.socket.gethostbyname")
@patch("maintenance.discovery.socket.socket")
def test_get_local_ip_address_falls_back_to_non_loopback_hostname_address(
    mock_socket_cls, mock_gethostbyname, mock_gethostbyname_ex
):
    mock_sock = mock_socket_cls.return_value.__enter__.return_value
    mock_sock.connect.side_effect = OSError
    mock_gethostbyname.return_value = "127.0.1.1"
    mock_gethostbyname_ex.return_value = ("host", [], ["127.0.1.1", "192.168.1.25"])

    assert get_local_ip_address() == "192.168.1.25"


@pytest.mark.django_db
@patch("maintenance.management.commands.advertise_crosscut.time.sleep")
@patch("maintenance.management.commands.advertise_crosscut.Zeroconf")
@patch("maintenance.management.commands.advertise_crosscut.build_service_info")
def test_advertise_crosscut_registers_and_unregisters_service(
    mock_build_service_info, mock_zeroconf_cls, mock_sleep
):
    info = Mock()
    info.name = "CrossCut._crosscut._tcp.local."
    info.port = 8000
    info.parsed_addresses.return_value = ["192.168.1.25"]
    mock_build_service_info.return_value = info
    zeroconf = mock_zeroconf_cls.return_value
    mock_sleep.side_effect = KeyboardInterrupt
    out = StringIO()

    call_command("advertise_crosscut", stdout=out)

    mock_build_service_info.assert_called_once_with(host=None, port=None)
    zeroconf.register_service.assert_called_once_with(info)
    zeroconf.unregister_service.assert_called_once_with(info)
    zeroconf.close.assert_called_once_with()
    output = out.getvalue()
    assert "Advertising CrossCut._crosscut._tcp.local. on 192.168.1.25:8000" in output
    assert "Health endpoint: /api/health/" in output
