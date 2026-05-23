import time

from django.core.management.base import BaseCommand
from zeroconf import Zeroconf

from maintenance.discovery import build_service_info, get_discovery_metadata


class Command(BaseCommand):
    help = "Advertise this CrossCut server over mDNS / DNS-SD for LAN discovery."

    def add_arguments(self, parser):
        parser.add_argument(
            "--host",
            help="LAN IPv4 address to advertise. Defaults to auto-detection.",
        )
        parser.add_argument(
            "--port",
            type=int,
            help="TCP port to advertise. Defaults to CROSSCUT_DISCOVERY_PORT.",
        )

    def handle(self, *args, **options):
        info = build_service_info(host=options.get("host"), port=options.get("port"))
        metadata = get_discovery_metadata()
        zeroconf = Zeroconf()
        zeroconf.register_service(info)
        self.stdout.write(
            self.style.SUCCESS(
                f"Advertising {info.name} on {info.parsed_addresses()[0]}:{info.port}"
            )
        )
        self.stdout.write(f"Health endpoint: {metadata['health_path']}")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            self.stdout.write("Stopping CrossCut LAN discovery advertiser...")
        finally:
            zeroconf.unregister_service(info)
            zeroconf.close()
