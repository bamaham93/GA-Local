import pytest

from django.test import SimpleTestCase

from inventory.buildsheet_tool import (
    OPTION_CODE_TO_FORM_KEY,
    OPTION_NAME_TO_FORM_KEY,
    validate_option_mapping_keys,
)

pytestmark = pytest.mark.fast


class BuildsheetOptionMappingTests(SimpleTestCase):
    def test_code_mapping_keys_are_uppercase(self):
        self.assertTrue(
            all(code == code.upper() for code in OPTION_CODE_TO_FORM_KEY),
            msg="OPTION_CODE_TO_FORM_KEY keys must be uppercase for normalized lookup.",
        )

    def test_name_mapping_keys_are_lowercase(self):
        self.assertTrue(
            all(name == name.lower() for name in OPTION_NAME_TO_FORM_KEY),
            msg="OPTION_NAME_TO_FORM_KEY keys must be lowercase for normalized lookup.",
        )

    def test_all_mapped_form_keys_exist_in_buildsheet_coords(self):
        self.assertEqual(
            validate_option_mapping_keys(),
            [],
            msg="Every mapped form key must exist in Buildsheet.option_coords_painted.",
        )
