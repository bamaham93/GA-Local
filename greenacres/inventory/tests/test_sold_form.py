import pytest

from django.test import SimpleTestCase

from inventory.forms import ShedSoldForm

pytestmark = pytest.mark.fast


class ShedSoldFormTests(SimpleTestCase):
    def test_clean_customer_code_uppercases_value(self):
        form = ShedSoldForm(data={"customer_code": "  abC-12  "})

        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["customer_code"], "ABC-12")
