from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


User = get_user_model()


class ReferenceRedirectTests(TestCase):
    def test_reference_index_redirects_to_wiki(self):
        response = self.client.get(reverse("reference:index"))

        self.assertRedirects(
            response,
            "/wiki/",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_reference_pages_redirect_to_migrated_wiki_pages(self):
        cases = [
            ("reference:crosscut_overview", "/wiki/crosscut/how-crosscut-works/"),
            ("reference:ebms", "/wiki/ebms/"),
            ("reference:vendor_links", "/wiki/vendor-links/"),
        ]

        for url_name, expected_url in cases:
            with self.subTest(url_name=url_name):
                response = self.client.get(reverse(url_name))
                self.assertRedirects(
                    response,
                    expected_url,
                    status_code=301,
                    fetch_redirect_response=False,
                )
