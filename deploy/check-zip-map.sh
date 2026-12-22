#!/usr/bin/env bash
# Run in the Django project directory with the deployment interpreter.
set -euo pipefail
python_bin="${1:?Pass the deployment Python interpreter}"

if ! "$python_bin" -c 'from django.contrib.gis.geos import GEOSGeometry; GEOSGeometry("POINT (0 0)")'; then
  echo "GeoDjango could not load GEOS/GDAL. Checking system packages."
  if command -v apt-get >/dev/null 2>&1; then
    if ! sudo -n apt-get update || ! sudo -n apt-get install -y --no-install-recommends libgeos-dev libgdal-dev; then
      echo "WARNING: GIS package installation failed. Verifying the installed fallback." >&2
    fi
  else
    echo "No apt-get available. Verifying the installed fallback." >&2
  fi
fi
# Fresh process after installation. Fail before migrations if neither engine works.
"$python_bin" manage.py check_zip_map
