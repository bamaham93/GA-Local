# greenacres/runner.py

from django.conf import settings
from django.test.runner import DiscoverRunner


class DiscoverOnlyInstalledAppsTestRunner(DiscoverRunner):
    def build_suite(self, test_labels=None, extra_tests=None, **kwargs):
        pass

        # Only include test labels from installed apps
        apps_to_test = [
            "accounts",
            "conditions",
            "delivery",
            "inventory",
            "leadtime",
            "maintenance",
            "reports",
            "webtools",
        ]
        filtered_labels = [
            app for app in apps_to_test if app in settings.INSTALLED_APPS
        ]

        return super().build_suite(
            filtered_labels if not test_labels else test_labels,
            extra_tests=extra_tests,
            **kwargs
        )
