# Outbound dummy WebSocket pilot

This standalone script never imports the CrossCut app or touches its data. Use a
dedicated virtual environment and a private directory for the SQLite state.
Configure the same random `BRIDGE_PILOT_TOKEN` on both pilot ends; do not use live
credentials. Only synthetic payloads are supported. Use a verified `wss` endpoint
if going off-machine; unencrypted `ws` is accepted only on loopback. The client
does not require any inbound port.

```sh
python -m pip install -r tools/bridge_pilot/requirements.txt
python tools/bridge_pilot/client.py --endpoint ws://127.0.0.1:8765/ws/pilot/ --state /path/to/private/pilot-client.sqlite3
```

Re-run with the same state after interruption to continue the same round trip.
Start a new trial with a fresh state file. Pending messages keep their ID and
retry state across process restarts; no live scheduler or deployment is added.
