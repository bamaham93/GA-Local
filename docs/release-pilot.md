# CrossCut single-run release pilot

This pilot does not deploy to live Dev or production. It starts only when
dispatched on main. The selected commit must have successful, non-scheduled
main push CI. The two smoke jobs check out that exact SHA, use a fresh
virtual environment and disposable SQLite database, and report the SHA and
upstream run. They never run a live deploy script or restart services.

Before dispatch, provision dedicated, non-admin runner accounts for Windows
and a Raspberry Pi with the `crosscut-pilot-windows` and `crosscut-pilot-pi`
labels respectively. Neither account should have access to live app folders,
databases, integration credentials, or service control. Verify Python 3.14
is available as `python`, Git is installed, and the OS GIS libraries required
by the selected revision are present. Do not put pilot labels on the live
deployment runners. Leave the workflow undispatched until both are online.

Pick a small, migration-free change for the first pilot. Check that the PR
ran Django and Playwright once and that the main push either reused its
exact-tree result or tested a changed tree. Dispatch on that still-current
main revision and compare both smoke summaries. A mismatch or smoke failure
is a failed pilot. Do not disable the current CI or deploy triggers.

Before live cutover, preserve and validate dev-only work, reconcile migration
history on backups, and agree on when production can proceed if the Windows
runner is delayed. Replace the live rollout only after review of the pilot.
