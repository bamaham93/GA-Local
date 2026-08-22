import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


class TwentySyncDeploymentTests(unittest.TestCase):
    def test_deploy_installs_and_checks_twenty_sync_worker(self):
        deploy_script = (REPO_ROOT / "deploy.sh").read_text(encoding="utf-8")

        self.assertIn("require_twenty_sync_config", deploy_script)
        self.assertIn("install_twenty_sync_service", deploy_script)
        self.assertIn('systemctl enable "$TWENTY_SYNC_SERVICE"', deploy_script)
        self.assertIn('systemctl restart "$TWENTY_SYNC_SERVICE"', deploy_script)
        self.assertIn(
            'systemctl is-active --quiet "$TWENTY_SYNC_SERVICE"', deploy_script
        )

    def test_deploy_accepts_self_hosted_twenty_webhook_url(self):
        deploy_script = (REPO_ROOT / "deploy.sh").read_text(encoding="utf-8")

        self.assertIn("/webhooks/workflows/", deploy_script)
        self.assertIn("/webhooks/workflow/", deploy_script)

    def test_worker_service_runs_continuous_sync_command(self):
        service = (
            REPO_ROOT / "deploy" / "systemd" / "crosscut-twenty-sync.service"
        ).read_text(encoding="utf-8")

        self.assertIn("EnvironmentFile=__ENV_FILE__", service)
        self.assertIn("WorkingDirectory=__PROJECT_DIR__", service)
        self.assertIn(
            "ExecStart=__VENV_BIN__/python manage.py sync_twenty --watch --interval 30",
            service,
        )
        self.assertIn("Restart=always", service)


if __name__ == "__main__":
    unittest.main()
