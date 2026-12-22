"""Exercise the ZIP map without a web request, database access or network I/O."""

from time import monotonic

from django.core.management.base import BaseCommand, CommandError
from pos import zcta
from webtools.zip_delivery_map import postal_places


class Command(BaseCommand):
    help = "Verify the delivery map engine, boundary data and postal lookup."
    requires_system_checks = []

    def handle(self, *args, **options):
        start = monotonic()
        try:
            backend = zcta.geometry_backend()[0]
            if backend == "Shapely":
                self.stderr.write("Native GeoDjango unavailable. Using Shapely.")
            metadata, shapes = zcta.load()
            nearby = zcta.intersect(shapes, (-84.7, 33.8, -84.4, 34.1))
            features = zcta.geojson(nearby)["features"]
            if (
                "30064" not in nearby
                or not features
                or not postal_places().get("30064")
            ):
                raise CommandError("ZIP map check failed for Marietta 30064.")
        except (ValueError, ImportError, OSError) as exc:
            raise CommandError(f"ZIP map check failed: {exc}") from exc
        self.stdout.write(
            f"ZIP map OK ({backend}, {metadata['release']}): {len(shapes)} areas, "
            f"{len(features)} around Marietta in {monotonic() - start:.2f}s."
        )
