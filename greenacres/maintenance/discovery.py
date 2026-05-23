import ipaddress
import socket

from django.conf import settings
from zeroconf import ServiceInfo


def _clean_service_type(service_type: str) -> str:
    service_type = service_type.strip()
    if not service_type.endswith("."):
        service_type = f"{service_type}."
    return service_type


def get_local_ip_address() -> str:
    """Return the LAN IP address that should be advertised over mDNS."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("8.8.8.8", 80))
            address = sock.getsockname()[0]
        except OSError:
            address = socket.gethostbyname(socket.gethostname())
            if address.startswith("127."):
                try:
                    _, _, addresses = socket.gethostbyname_ex(socket.gethostname())
                except OSError:
                    addresses = []
                address = next(
                    (candidate for candidate in addresses if not candidate.startswith("127.")),
                    address,
                )

    if address.startswith("127."):
        raise RuntimeError(
            "Could not determine a non-loopback LAN address. "
            "Set CROSSCUT_DISCOVERY_HOST or pass --host."
        )
    return address


def get_discovery_metadata():
    """Return the advertised metadata for CrossCut discovery."""
    return {
        "app": settings.CROSSCUT_DISCOVERY_APP,
        "env": settings.CROSSCUT_DISCOVERY_ENV,
        "version": str(getattr(settings, "BUILD_NUMBER", "000000")),
        "health_path": settings.CROSSCUT_DISCOVERY_HEALTH_PATH,
    }


def build_service_info(
    host: str | None = None, port: int | None = None
) -> ServiceInfo:
    """Create the Zeroconf ServiceInfo payload for CrossCut.

    Host selection priority is: explicit ``host`` argument, then
    ``CROSSCUT_DISCOVERY_HOST``, then auto-detected LAN IPv4. The selected host
    must be a literal IPv4 address.
    """
    service_type = _clean_service_type(settings.CROSSCUT_DISCOVERY_SERVICE_TYPE)
    instance_name = settings.CROSSCUT_DISCOVERY_SERVICE_NAME.strip() or "CrossCut"
    host = host or settings.CROSSCUT_DISCOVERY_HOST or get_local_ip_address()
    # Validate that the advertised host is a literal IPv4 address.
    validated_host = ipaddress.ip_address(host)
    if validated_host.version != 4:
        raise ValueError("Discovery host must be an IPv4 address.")
    metadata = {key: str(value) for key, value in get_discovery_metadata().items()}
    return ServiceInfo(
        type_=service_type,
        name=f"{instance_name}.{service_type}",
        addresses=[validated_host.packed],
        port=port or settings.CROSSCUT_DISCOVERY_PORT,
        properties=metadata,
    )
