from django.urls import path

from . import views

urlpatterns = [
    path("email/received/", views.staff_email_subjects, name="webtools_staff_email_subjects"),
    path("email/compose/", views.staff_email_compose, name="webtools_staff_email_compose"),
    path("", views.webtools_index, name="webtools_index"),
    path(
        "inventory-count-explainer/",
        views.inventory_count_explainer,
        name="inventory_count_explainer",
    ),
    path("email-test/", views.email_test, name="webtools_email_test"),
    path(
        "email-credentials/",
        views.email_credentials,
        name="webtools_email_credentials",
    ),
    path("shed_calculations", views.shed_calculations, name="shed_calculations"),
    path(
        "comparison/pdf/",
        views.webtools_comparison_pdf,
        name="webtools_comparison_pdf",
    ),
]
