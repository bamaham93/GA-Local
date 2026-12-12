# reports/urls.py
from django.urls import path

from . import views

urlpatterns = [
    path("sold/", views.sold_shed_report, name="sold_shed_report"),
    path("inventory/", views.inventory_report, name="inventory_report"),
    path("inventory/pdf/", views.inventory_report_pdf, name="inventory_report_pdf"),
    path("explorer/", views.inventory_explorer, name="inventory_explorer"),
    path(
        "explorer/data/",
        views.inventory_explorer_data,
        name="inventory_explorer_data",
    ),
    path("shed-signs/pdf", views.shed_signs_pdf),
    path("shed-signs/pdf/", views.shed_signs_pdf, name="shed_signs_pdf"),
    path("shed_signs/pdf", views.shed_signs_pdf, name="shed_signs_pdf_underscore"),
    path("shed_signs/pdf/", views.shed_signs_pdf),
    path("executive/", views.executive_report, name="executive_report"),
    path("executive/pdf/", views.executive_report_pdf, name="executive_report_pdf"),
    path("forecast/", views.inventory_forecast, name="inventory_forecast"),
]
