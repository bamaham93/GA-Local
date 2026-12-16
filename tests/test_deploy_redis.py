"""deploy.sh's Redis step: try Redis; if it is not installed, run the separate
deploy/install-redis.sh, start it, and carry on.

The real functions from deploy.sh run under bash with sudo, systemctl and git
replaced by stubs, and a tiny Python server standing in for Redis, so no
Redis, root or systemd is needed.
"""

import os
import shutil
import socket
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEPLOY = REPO_ROOT / "deploy.sh"
BASH = shutil.which("bash")

PONG_SERVER = textwrap.dedent("""
    import socket, sys
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", int(sys.argv[1]))); s.listen(5)
    while True:
        c, _ = s.accept()
        c.recv(64); c.sendall(b"+PONG\\r\\n"); c.close()
    """)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _deploy_functions():
    text = DEPLOY.read_text(encoding="utf-8")
    start = text.index("scheduled_jobs_disabled() {")
    end = text.index("retire_db_backup_timer() {")
    return text[start:end]


@unittest.skipIf(BASH is None or sys.platform == "win32", "needs bash")
class EnsureRedisReadyTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.tmp = Path(tempfile.mkdtemp())
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.port = _free_port()
        self.pidfile = self.tmp / "pong.pid"
        (self.tmp / "pong.py").write_text(PONG_SERVER)
        start_redis = (
            f'"{sys.executable}" "{self.tmp}/pong.py" {self.port} '
            f'>/dev/null 2>&1 & echo $! > "{self.pidfile}"; sleep 0.3'
        )
        self.start_redis = start_redis
        self._stub("sudo", 'exec "$@"')
        self._stub(
            "systemctl",
            f"""
            echo "systemctl $*" >> "{self.tmp}/log"
            case "$1" in
              list-unit-files)
                [ -f "{self.tmp}/unit_present" ] && [ "$2" = redis-server.service ] \\
                  && echo "redis-server.service enabled enabled" ;;
              enable) {start_redis} ;;
            esac
            exit 0
            """,
        )
        # The fake installer "installs" Redis by starting the stand-in, unless
        # the test asks it to fail.
        (self.tmp / "installer_body.sh").write_text(start_redis + "\n")
        self._stub(
            "git",
            f"""
            echo "git $*" >> "{self.tmp}/log"
            echo '#!/usr/bin/env bash'
            echo 'echo "[installer] ran" >> "{self.tmp}/log"'
            if [ -f "{self.tmp}/installer_rc" ]; then
              echo "exit $(cat "{self.tmp}/installer_rc")"
            else
              cat "{self.tmp}/installer_body.sh"
            fi
            """,
        )

    def tearDown(self):
        if self.pidfile.exists():
            try:
                os.kill(int(self.pidfile.read_text().strip()), 9)
            except (OSError, ValueError):
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
        path.chmod(0o755)

    def _run(self):
        script = _deploy_functions() + textwrap.dedent(f"""
                SCHEDULED_JOBS_OFF_MARKER="{self.tmp}/off"
                REDIS_HOST=127.0.0.1
                REDIS_PORT={self.port}
                BRANCH=main
                sleep() {{ command sleep 0.2; }}
                ensure_redis_ready
                """)
        # Only the stubs and the basic tools: the host's own redis-server and
        # systemctl must not be found.
        tools = self.tmp / "tools"
        tools.mkdir(exist_ok=True)
        for tool in ("bash", "mktemp", "rm", "grep", "cat", "env", "sleep", "test"):
            found = shutil.which(tool)
            if found and not (tools / tool).exists():
                (tools / tool).symlink_to(found)
        env = {"PATH": f"{self.bin}:{tools}", "HOME": str(self.tmp)}
        result = subprocess.run(
            [BASH, "-c", script],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        log = (self.tmp / "log").read_text() if (self.tmp / "log").exists() else ""
        return result, log

    def test_running_redis_is_left_alone(self):
        subprocess.run([BASH, "-c", self.start_redis], check=True)
        result, log = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Redis is running", result.stdout)
        self.assertNotIn("[installer]", log)
        self.assertNotIn("enable", log)

    def test_missing_redis_runs_install_script_then_carries_on(self):
        result, log = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Redis is not installed", result.stdout)
        self.assertIn("git show origin/main:deploy/install-redis.sh", log)
        self.assertIn("[installer] ran", log)
        self.assertIn("Redis is running", result.stdout)

    def test_installed_but_stopped_redis_is_started_not_reinstalled(self):
        (self.tmp / "unit_present").touch()
        result, log = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("systemctl enable --now redis-server.service", log)
        self.assertNotIn("[installer]", log)

    def test_failed_install_aborts_before_anything_changes(self):
        (self.tmp / "installer_rc").write_text("1")
        result, log = self._run()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "Redis install FAILED -- deploy aborted, nothing was changed", result.stdout
        )

    def test_scheduled_jobs_off_skips_redis(self):
        (self.tmp / "off").touch()
        result, log = self._run()
        self.assertEqual(result.returncode, 0)
        self.assertIn("skipping the Redis check", result.stdout)
        self.assertEqual(log, "")


class DeployRedisOrderingTests(unittest.TestCase):
    def test_redis_check_runs_before_the_working_tree_changes(self):
        script = DEPLOY.read_text(encoding="utf-8")
        self.assertLess(
            script.index("\nensure_redis_ready\n"),
            script.index('git reset --hard "origin/$BRANCH"'),
        )

    def test_install_script_is_separate_and_executable(self):
        installer = REPO_ROOT / "deploy" / "install-redis.sh"
        self.assertTrue(installer.exists())
        if sys.platform != "win32":
            self.assertTrue(os.access(installer, os.X_OK))
        self.assertIn("redis-server", installer.read_text(encoding="utf-8"))

    def test_job_units_alert_on_failure_and_honour_off_switch(self):
        for unit in ("ga-celery-worker.service", "ga-celery-beat.service"):
            text = (REPO_ROOT / "deploy" / "systemd" / unit).read_text(encoding="utf-8")
            self.assertIn("OnFailure=crosscut-alert@%n.service", text, unit)
            self.assertIn(
                "ConditionPathExists=!/etc/ga-local/disable-scheduled-jobs", text, unit
            )
        beat = (REPO_ROOT / "deploy" / "systemd" / "ga-celery-beat.service").read_text(
            encoding="utf-8"
        )
        self.assertIn("maintenance.scheduler:ApprovedJobScheduler", beat)

    def test_old_backup_timer_is_retired(self):
        script = DEPLOY.read_text(encoding="utf-8")
        self.assertIn("\nretire_db_backup_timer\n", script)
        self.assertIn('systemctl disable --now "$DB_BACKUP_UNIT.timer"', script)
        for suffix in ("service", "timer"):
            self.assertFalse(
                (
                    REPO_ROOT / "deploy" / "systemd" / f"crosscut-db-backup.{suffix}"
                ).exists()
            )


if __name__ == "__main__":
    unittest.main()
