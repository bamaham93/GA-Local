"""Prepare a local regional artifact; never used by request handling."""

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from django.core.management.base import BaseCommand, CommandError
from pos.zcta import geojson, validate

SOURCE = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Current/MapServer/2"
BBOX = "-91,24,-75,40"


def fetch(url, params):
    with urlopen(url + "?" + urlencode(params), timeout=120) as response:
        result = json.load(response)
    if "error" in result:
        raise CommandError(str(result["error"]))
    return result


class Command(BaseCommand):
    help = (
        "Prepare/validate WGS84 Southeast ZCTAs outside request handling. No DB writes."
    )

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True)
        parser.add_argument(
            "--input", help="Revalidate an existing versioned local artifact offline"
        )
        parser.add_argument(
            "--release", help="Required label for a fresh Census download"
        )

    def handle(self, *args, **options):
        try:
            if options["input"]:
                document = json.loads(
                    Path(options["input"]).read_text(encoding="utf-8")
                )
            else:
                if not options["release"]:
                    raise CommandError("--release is required for a download")
                info = fetch(SOURCE, {"f": "json"})
                # Fail if Census changes this field/vintage rather than guessing.
                if not any(
                    f["name"] == "ZCTA5" and f.get("length") == 5
                    for f in info["fields"]
                ):
                    raise CommandError(
                        "Census ZCTA5 schema changed; review the source."
                    )
                ids = fetch(
                    SOURCE + "/query",
                    {
                        "f": "json",
                        "where": "1=1",
                        "geometry": BBOX,
                        "geometryType": "esriGeometryEnvelope",
                        "inSR": 4326,
                        "spatialRel": "esriSpatialRelIntersects",
                        "returnIdsOnly": "true",
                    },
                )["objectIds"]
                features = []
                for offset in range(0, len(ids), 100):
                    batch = fetch(
                        SOURCE + "/query",
                        {
                            "f": "geojson",
                            "objectIds": ",".join(
                                map(str, sorted(ids)[offset : offset + 100])
                            ),
                            "outFields": "ZCTA5",
                            "outSR": 4326,
                            "returnGeometry": "true",
                        },
                    )
                    if batch.get("exceededTransferLimit") or len(
                        batch["features"]
                    ) != len(ids[offset : offset + 100]):
                        raise CommandError("Census returned an incomplete batch")
                    for feature in batch["features"]:
                        feature["properties"] = {"zip": feature["properties"]["ZCTA5"]}
                        features.append(feature)
                    self.stdout.write(f"Downloaded {len(features)}/{len(ids)} ZCTAs")
                    self.stdout.flush()
                document = {
                    "type": "FeatureCollection",
                    "features": sorted(features, key=lambda f: f["properties"]["zip"]),
                    "metadata": {
                        "release": options["release"],
                        "source": SOURCE,
                        "region": "Southeast envelope " + BBOX,
                        "source_description": info["description"],
                        "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    },
                }
            metadata, rows = validate(document)
            # Simplify with topology preserved once at preparation; retain multipart areas.
            artifact = geojson(rows)
            artifact["metadata"] = metadata
            validate(artifact)
            data = (
                json.dumps(artifact, separators=(",", ":"), sort_keys=True) + "\n"
            ).encode()
            output = Path(options["output"])
            output.parent.mkdir(parents=True, exist_ok=True)
            temp_path = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=output.parent, delete=False
                ) as temporary:
                    temp_path = temporary.name
                    temporary.write(data)
                os.replace(temp_path, output)
            finally:
                if temp_path and os.path.exists(temp_path):
                    os.unlink(temp_path)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Validated {len(rows)} ZCTAs; sha256={hashlib.sha256(data).hexdigest()}"
                )
            )
        except (ValueError, OSError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
