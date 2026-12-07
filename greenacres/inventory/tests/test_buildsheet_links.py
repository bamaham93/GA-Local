import pytest

from pathlib import Path

import pytest

from django.test import SimpleTestCase

pytestmark = pytest.mark.fast


class BuildsheetLinkTemplateTests(SimpleTestCase):
    def test_buildsheet_buttons_open_in_new_tab(self):
        template_dir = Path(__file__).resolve().parents[2] / "templates"
        offenders = []

        for template_path in template_dir.rglob("*.html"):
            content = template_path.read_text(encoding="utf-8")
            for line_number, line in enumerate(content.splitlines(), start=1):
                if "filled_form" not in line:
                    continue
                if 'target="_blank"' not in line or 'rel="noopener noreferrer"' not in line:
                    offenders.append(f"{template_path.relative_to(template_dir)}:{line_number}")

        self.assertEqual([], offenders)
