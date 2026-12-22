from django.urls import path

from . import views, zip_delivery_map

urlpatterns = [
    path("zip-delivery-map/lasso/", zip_delivery_map.lasso, name="delivery_lasso"),
    path(
        "zip-delivery-map/zip/<int:pk>/",
        zip_delivery_map.zip_detail,
        name="delivery_zip_detail",
    ),
    path(
        "zip-delivery-map/group/<int:pk>/",
        zip_delivery_map.group_detail,
        name="delivery_group_detail",
    ),
    path(
        "zip-delivery-map/", zip_delivery_map.editor, name="webtools_zip_delivery_map"
    ),
    path(
        "zip-delivery-map/boundaries/",
        zip_delivery_map.boundaries,
        name="webtools_zip_delivery_boundaries",
    ),
    path(
        "email/received/",
        views.staff_email_subjects,
        name="webtools_staff_email_subjects",
    ),
    path(
        "email/compose/", views.staff_email_compose, name="webtools_staff_email_compose"
    ),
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
