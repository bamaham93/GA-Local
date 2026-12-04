"""
Maintenance jobs, and the backup primitives they share.

``create_sqlite_backup_artifact`` is the primitive: it is called by the
admin-triggered backup email, by the ``email_db_backup`` management command
that the weekly systemd timer runs, and by the ``backup_sqlite_db`` Celery
task below.

Note that no Celery worker or beat runs in production -- ``deploy.sh``
installs only the ``crosscut`` and ``crosscut-twenty-sync`` units -- so the
task is currently dormant. Scheduled backups go through the systemd timer
instead; see ``docs/background-jobs.md``.
"""

import gzip
import logging
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from celery import shared_task
from django.conf import settings

logger = logging.getLogger(__name__)


def _get_backup_dir() -> Path:
    """Return the backup directory path, creating it if necessary."""
    backup_dir = Path(
        getattr(settings, "BACKUP_DIR", str(Path(settings.BASE_DIR) / "backups"))
    )
    backup_dir.mkdir(parents=True, exist_ok=True)
    return backup_dir


def prune_backup_artifacts(keep: int | None = None) -> list[Path]:
    """Delete all but the newest *keep* backup artifacts.

    Nothing pruned these before, and production is a Pi on an SD card. Returns
    the paths removed. Failure to delete is logged and skipped: losing a prune
    must never cost us the backup that was just made.
    """
    if keep is None:
        keep = getattr(settings, "BACKUP_RETENTION_COUNT", 8)
    if keep <= 0:
        return []

    artifacts = sorted(
        _get_backup_dir().glob("greenacres-*.sqlite3.gz"),
        key=lambda path: path.name,
        reverse=True,
    )

    removed = []
    for stale in artifacts[keep:]:
        try:
            stale.unlink()
        except OSError:
            logger.warning("Could not prune old backup artifact: %s", stale)
            continue
        removed.append(stale)

    if removed:
        logger.info(
            "Pruned %s old backup artifact(s), keeping %s", len(removed), keep
        )
    return removed


def _backup_sqlite(source_path: Path, dest_path: Path) -> None:
    """
    Create a consistent SQLite backup using the online backup API.

    The sqlite3 backup() method performs a hot backup that is safe even
    while other connections are reading or writing the database.
    """
    src_conn = sqlite3.connect(str(source_path))
    dst_conn = sqlite3.connect(str(dest_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


def _compress_file(source_path: Path, dest_path: Path) -> None:
    """Compress *source_path* to *dest_path* using gzip."""
    with open(source_path, "rb") as f_in, gzip.open(dest_path, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)


def deliver_backup(artifact_path: Path, metadata: dict) -> None:
    """
    Stub: deliver the backup artifact to its final destination.

    Replace (or extend) this function when a delivery method is chosen.
    Current options under consideration:
      - Email as attachment (small DBs only)
      - Upload to S3 / NAS + email a pre-signed link

    TODO: implement delivery once the storage strategy is finalised.
    """
    logger.info(
        "deliver_backup stub called — no delivery configured. "
        "artifact=%s size_bytes=%s",
        artifact_path,
        metadata.get("size_bytes"),
    )


def create_sqlite_backup_artifact() -> dict:
    """
    Create a compressed SQLite backup artifact and return metadata.

    The caller owns any delivery step so the same backup primitive can be used
    by scheduled tasks and admin-triggered sends.
    """
    db_path = Path(settings.DATABASES["default"]["NAME"])

    if not db_path.exists():
        raise FileNotFoundError(f"SQLite database not found at {db_path}")

    backup_dir = _get_backup_dir()
    timestamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d-%H%M%S")
    artifact_name = f"greenacres-{timestamp}.sqlite3.gz"
    artifact_path = backup_dir / artifact_name

    logger.info("Starting SQLite backup: source=%s", db_path)

    # Step 1 - consistent hot backup into a temporary file.
    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        _backup_sqlite(db_path, tmp_path)
        _compress_file(tmp_path, artifact_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    size_bytes = artifact_path.stat().st_size
    metadata = {
        "path": str(artifact_path),
        "size_bytes": size_bytes,
        "timestamp": timestamp,
    }

    logger.info(
        "SQLite backup complete: artifact=%s size_bytes=%s",
        artifact_path,
        size_bytes,
    )

    prune_backup_artifacts()
    return metadata


@shared_task(
    bind=True,
    name="maintenance.tasks.backup_sqlite_db",
    queue="maintenance",
    max_retries=2,
    default_retry_delay=60,
)
def backup_sqlite_db(self):
    """
    Create a compressed backup of the SQLite database.

    Steps
    -----
    1. Locate the database file from Django settings.
    2. Use sqlite3's online backup API for a consistent snapshot.
    3. Compress the snapshot with gzip.
    4. Log the artifact path and size.
    5. Call ``deliver_backup`` stub (no-op until delivery is implemented).

    Returns a metadata dict with keys: ``path``, ``size_bytes``, ``timestamp``.
    """
    metadata = create_sqlite_backup_artifact()
    deliver_backup(Path(metadata["path"]), metadata)
    return metadata
