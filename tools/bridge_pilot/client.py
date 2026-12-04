"""Outbound-only, single-message synthetic bridge pilot. Never imports CrossCut."""
import argparse
import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from urllib.parse import urlsplit

from websockets.exceptions import ConnectionClosed, InvalidHandshake
from websockets.sync.client import connect

TEXT = "dummy bridge check"


def wire(kind, **fields):
    return {"v": 1, "kind": kind, **fields}


def make_message(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS pilot "
        "(singleton INTEGER PRIMARY KEY CHECK (singleton=1), id TEXT NOT NULL, "
        "attempts INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL DEFAULT 0, "
        "receipt INTEGER NOT NULL DEFAULT 0, result TEXT, rejected INTEGER NOT NULL DEFAULT 0)"
    )
    with db:
        db.execute("INSERT OR IGNORE INTO pilot (singleton,id) VALUES (1,?)", (str(uuid.uuid4()),))
    return db.execute("SELECT id FROM pilot WHERE singleton=1").fetchone()[0]


def endpoint_allowed(endpoint):
    value = urlsplit(endpoint)
    if value.username or value.password or value.query or value.fragment or not value.hostname:
        return False
    if value.path != "/ws/pilot/":
        return False
    return value.scheme == "wss" or (
        value.scheme == "ws" and value.hostname in {"127.0.0.1", "::1", "localhost"}
    )


class PilotFailure(Exception):
    pass


class Rejected(PilotFailure):
    pass


def exchange(db, sock, mid, *, retry_after=3):
    _, _, receipt, result = db.execute(
        "SELECT attempts,due,receipt,result FROM pilot WHERE singleton=1"
    ).fetchone()
    if not receipt:
        sock.send(json.dumps(wire("message", id=mid, type="pilot.echo", payload={"text": TEXT})))
    if result:
        sock.send(json.dumps(wire("ack", ref=result)))
    until = time.monotonic() + retry_after
    while not (receipt and result):
        remaining = until - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("pending receipt or result")
        obj = json.loads(sock.recv(timeout=remaining))
        if not isinstance(obj, dict) or type(obj.get("v")) is not int or obj["v"] != 1:
            raise PilotFailure("Invalid bridge version")
        kind = obj.get("kind")
        key = obj.get("ref")
        if kind == "ack" and key == mid and set(obj) == {"v", "kind", "ref"}:
            with db:
                db.execute("UPDATE pilot SET receipt=1 WHERE singleton=1")
            receipt = True
        elif kind == "reject" and key == mid:
            with db:
                db.execute("UPDATE pilot SET rejected=1 WHERE singleton=1")
            raise Rejected("The bridge permanently rejected the pilot message")
        elif (kind == "message" and obj.get("type") == "pilot.result"
              and obj.get("payload") == {"ref": mid, "text": TEXT}
              and set(obj) == {"v", "kind", "id", "type", "payload"}):
            rid = obj.get("id")
            try:
                valid_id = isinstance(rid, str) and str(uuid.UUID(rid)) == rid
            except ValueError:
                valid_id = False
            if not valid_id or (result and result != rid):
                raise PilotFailure("Invalid or conflicting result ID")
            with db:
                db.execute("UPDATE pilot SET result=? WHERE singleton=1", (rid,))
            result = rid
            sock.send(json.dumps(wire("ack", ref=result)))
        else:
            raise PilotFailure("Unexpected message during synthetic round trip")


def run(endpoint, token, db):
    mid = make_message(db)
    if db.execute("SELECT rejected FROM pilot WHERE singleton=1").fetchone()[0]:
        raise Rejected("The bridge previously rejected this trial; use a fresh state file")
    started = time.monotonic()
    while True:
        attempts, due, receipt, result = db.execute(
            "SELECT attempts,due,receipt,result FROM pilot WHERE singleton=1"
        ).fetchone()
        if attempts >= 6 and not (receipt and result):
            raise PilotFailure("Retry budget exhausted; inspect the private pilot database")
        if not (receipt and result):
            time.sleep(max(0.0, due - time.time()))
            with db:
                db.execute("UPDATE pilot SET attempts=attempts+1,due=? WHERE singleton=1",
                           (time.time() + min(60, 2 ** attempts),))
        try:
            with connect(endpoint, additional_headers={"Authorization": "Bearer " + token},
                         open_timeout=5, close_timeout=2, max_size=4096,
                         proxy=None, ping_interval=20, ping_timeout=10) as sock:
                exchange(db, sock, mid)
            print(f"Dummy round trip confirmed ({(time.monotonic() - started) * 1000:.0f} ms)")
            return
        except (ConnectionClosed, TimeoutError, OSError):
            if receipt and result:
                raise PilotFailure("Could not reconnect to acknowledge the saved result") from None
        except (InvalidHandshake, ValueError):
            raise PilotFailure("Invalid or unauthorized pilot endpoint response") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--state", required=True, help="SQLite file in a private pilot-only directory")
    args = parser.parse_args()
    token = os.environ.get("BRIDGE_PILOT_TOKEN", "")
    if not endpoint_allowed(args.endpoint) or len(token) < 32 or not token.isascii():
        parser.error("Use a dedicated pilot endpoint and configure BRIDGE_PILOT_TOKEN")
    os.umask(0o077)
    try:
        with closing(sqlite3.connect(args.state)) as db:
            run(args.endpoint, token, db)
    except (PilotFailure, sqlite3.Error) as exc:
        print(str(exc) if isinstance(exc, PilotFailure) else "Pilot state is unavailable", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
