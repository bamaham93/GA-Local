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


class NginxTlsOptInTests(unittest.TestCase):
    """TLS is configured on the server, so a deploy must never depend on it."""

    def setUp(self):
        self.conf = (REPO_ROOT / "deploy" / "nginx" / "crosscut.conf").read_text(
            encoding="utf-8"
        )
        self.directives = [
            line.strip()
            for line in self.conf.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]

    def test_server_names_include_the_pi_hostname(self):
        self.assertIn("gaga.local gaga", self.conf)

    def test_tls_comes_from_an_optional_wildcard_include(self):
        self.assertIn("include /etc/nginx/crosscut-tls/*.conf;", self.directives)

    def test_repo_conf_never_references_certificate_files(self):
        """A missing certificate would fail nginx -t and break the deploy."""
        joined = "\n".join(self.directives)

        self.assertNotIn("ssl_certificate", joined)
        self.assertNotIn("listen 443", joined)

    def test_example_tls_include_has_the_listener_and_certificate_paths(self):
        example = (
            REPO_ROOT / "deploy" / "nginx" / "crosscut-tls.conf.example"
        ).read_text(encoding="utf-8")

        self.assertIn("listen 443 ssl default_server;", example)
        self.assertIn("ssl_certificate     /etc/ssl/crosscut/gaga.pem;", example)
        self.assertIn("ssl_certificate_key /etc/ssl/crosscut/gaga-key.pem;", example)

    def test_ca_download_snippet_serves_only_the_public_certificate(self):
        example = (
            REPO_ROOT / "deploy" / "nginx" / "crosscut-ca-download.conf.example"
        ).read_text(encoding="utf-8")
        directives = [
            line.strip()
            for line in example.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]

        self.assertIn("location = /rootCA.crt {", directives)
        self.assertIn("alias /etc/ssl/crosscut/rootCA.crt;", directives)
        # An exact-match location exposes one file, not the directory that also
        # holds the server's private key, and never mentions a key.
        joined = "\n".join(directives).lower()
        self.assertNotIn("key", joined)
        self.assertNotIn("autoindex", joined)
        self.assertNotIn("/etc/ssl/crosscut/;", joined)

    def test_repo_conf_does_not_serve_the_certificate_itself(self):
        """The download is opt-in via the include, like TLS."""
        self.assertNotIn("rootCA", "\n".join(self.directives))


if __name__ == "__main__":
    unittest.main()


class DeployNeverCancelledMidRunTests(unittest.TestCase):
    def test_deploy_workflows_queue_instead_of_cancelling(self):
        for name in ("deploy-prod.yml", "deploy-dev.yml"):
            text = (REPO_ROOT / ".github" / "workflows" / name).read_text(
                encoding="utf-8"
            )
            self.assertIn("cancel-in-progress: false", text, name)
            self.assertNotIn("cancel-in-progress: true", text, name)

    def test_deploy_script_ignores_stop_signals_before_changing_anything(self):
        script = (REPO_ROOT / "deploy.sh").read_text(encoding="utf-8")
        guard = script.index("trap '' HUP INT TERM")
        self.assertLess(guard, script.index("git reset --hard \"origin/$BRANCH\""))
        self.assertLess(guard, script.index("manage.py migrate"))
