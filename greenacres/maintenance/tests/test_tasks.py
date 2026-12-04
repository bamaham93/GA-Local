"""
Tests for maintenance tasks.

These tests call the task functions directly (not via Celery worker)
so no Redis or worker process is required in CI.
"""

import gzip
import sqlite3
from pathlib import Path

import pytest

from maintenance.tasks import (
    _backup_sqlite,
    _compress_file,
    _get_backup_dir,
    backup_sqlite_db,
    deliver_backup,
    prune_backup_artifacts,
)


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def tmp_db(tmp_path):
    """Create a minimal SQLite database for testing."""
    db_path = tmp_path / "test.sqlite3"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
        conn.execute("INSERT INTO t VALUES (1, 'hello')")
        conn.commit()
    return db_path


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------


def test_get_backup_dir_creates_directory(tmp_path, settings):
    """_get_backup_dir() must create the directory if it does not exist."""
    target = tmp_path / "new_backups"
    settings.BACKUP_DIR = str(target)
    result = _get_backup_dir()
    assert result == target
    assert target.is_dir()


def test_get_backup_dir_returns_path_object(tmp_path, settings):
    """_get_backup_dir() must always return a Path object."""
    settings.BACKUP_DIR = str(tmp_path / "backups2")
    result = _get_backup_dir()
    assert isinstance(result, Path)


def test_backup_sqlite_produces_readable_database(tmp_db, tmp_path):
    """_backup_sqlite() must create a valid, readable SQLite file."""
    dest = tmp_path / "backup.sqlite3"
    _backup_sqlite(tmp_db, dest)
    assert dest.exists()
    with sqlite3.connect(str(dest)) as conn:
        rows = conn.execute("SELECT val FROM t WHERE id=1").fetchall()
    assert rows == [("hello",)]


def test_compress_file_produces_valid_gzip(tmp_db, tmp_path):
    """_compress_file() must produce a valid gzip file."""
    compressed = tmp_path / "backup.sqlite3.gz"
    _compress_file(tmp_db, compressed)
    assert compressed.exists()
    with gzip.open(compressed, "rb") as f:
        data = f.read()
    assert len(data) > 0


def test_deliver_backup_stub_is_a_noop(tmp_path, caplog):
    """deliver_backup() stub must log a specific message and not raise."""
    import logging

    artifact = tmp_path / "backup.sqlite3.gz"
    artifact.write_bytes(b"fake")
    with caplog.at_level(logging.INFO, logger="maintenance.tasks"):
        deliver_backup(artifact, {"path": str(artifact), "size_bytes": 4, "timestamp": "20240101-000000"})
    assert "deliver_backup stub" in caplog.text
    assert "no delivery configured" in caplog.text
    assert str(artifact) in caplog.text


# ---------------------------------------------------------------------------
# Integration-style tests (task called directly, no broker required)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_backup_sqlite_db_task_creates_artifact(tmp_path, settings):
    """backup_sqlite_db() must write a .gz artifact and return metadata."""
    # Point the settings at a real (temporary) SQLite database
    db_path = tmp_path / "app.sqlite3"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("CREATE TABLE x (id INTEGER)")
        conn.commit()

    settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(db_path)}}
    settings.BACKUP_DIR = str(tmp_path / "backups")

    result = backup_sqlite_db.run()  # call the underlying function directly

    assert result["size_bytes"] > 0
    artifact = Path(result["path"])
    assert artifact.exists()
    assert artifact.suffix == ".gz"
    assert artifact.name.startswith("greenacres-")


@pytest.mark.django_db
def test_backup_sqlite_db_task_raises_when_db_missing(tmp_path, settings):
    """backup_sqlite_db() must raise FileNotFoundError for a missing DB."""
    settings.DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(tmp_path / "nonexistent.sqlite3"),
        }
    }
    settings.BACKUP_DIR = str(tmp_path / "backups")

    with pytest.raises(FileNotFoundError):
        backup_sqlite_db.run()


@pytest.mark.django_db
def test_backup_sqlite_db_artifact_is_valid_gzip(tmp_path, settings):
    """The artifact produced by backup_sqlite_db() must be a valid gzip file."""
    db_path = tmp_path / "app.sqlite3"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("CREATE TABLE y (id INTEGER)")
        conn.commit()

    settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(db_path)}}
    settings.BACKUP_DIR = str(tmp_path / "backups")

    result = backup_sqlite_db.run()
    artifact = Path(result["path"])

    with gzip.open(artifact, "rb") as f:
        data = f.read()

    # The gzip content should be a valid SQLite database (starts with the SQLite magic bytes)
    assert data[:16] == b"SQLite format 3\x00"


@pytest.mark.django_db
def test_backup_sqlite_db_calls_deliver_backup(tmp_path, settings, caplog):
    """backup_sqlite_db() must call deliver_backup after creating the artifact."""
    import logging

    db_path = tmp_path / "app.sqlite3"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("CREATE TABLE z (id INTEGER)")
        conn.commit()

    settings.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": str(db_path)}}
    settings.BACKUP_DIR = str(tmp_path / "backups")

    with caplog.at_level(logging.INFO, logger="maintenance.tasks"):
        backup_sqlite_db.run()

    # The deliver_backup stub logs this message; presence confirms it was called.
    assert "deliver_backup stub" in caplog.text


# ---------------------------------------------------------------------------
# Artifact retention
# ---------------------------------------------------------------------------


def test_prune_backup_artifacts_keeps_newest(tmp_path, settings):
    """Nothing pruned artifacts before; production is a Pi on an SD card."""
    settings.BACKUP_DIR = str(tmp_path)
    names = [
        "greenacres-20260101-000000.sqlite3.gz",
        "greenacres-20260108-000000.sqlite3.gz",
        "greenacres-20260115-000000.sqlite3.gz",
        "greenacres-20260122-000000.sqlite3.gz",
    ]
    for name in names:
        (tmp_path / name).write_bytes(b"artifact")

    removed = prune_backup_artifacts(keep=2)

    assert {path.name for path in removed} == set(names[:2])
    remaining = sorted(path.name for path in tmp_path.glob("greenacres-*.sqlite3.gz"))
    assert remaining == names[2:]


def test_prune_backup_artifacts_disabled_when_keep_is_zero(tmp_path, settings):
    settings.BACKUP_DIR = str(tmp_path)
    (tmp_path / "greenacres-20260101-000000.sqlite3.gz").write_bytes(b"artifact")

    assert prune_backup_artifacts(keep=0) == []
    assert len(list(tmp_path.glob("greenacres-*.sqlite3.gz"))) == 1


def test_prune_backup_artifacts_ignores_unrelated_files(tmp_path, settings):
    settings.BACKUP_DIR = str(tmp_path)
    (tmp_path / "greenacres-20260101-000000.sqlite3.gz").write_bytes(b"artifact")
    (tmp_path / "notes.txt").write_text("keep me")

    prune_backup_artifacts(keep=0)

    assert (tmp_path / "notes.txt").exists()
