from django.urls import path

from . import views

app_name = "pos"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("site-prep/", views.site_prep, name="site_prep"),
    path("calculator/", views.calculator, name="calculator"),
    path("sale-calculator/", views.sale_calculator, name="sale_calculator"),
    path(
        "lead-time-calculator/",
        views.lead_time_calculator,
        name="lead_time_calculator",
    ),
    path("delivery-calculator/", views.delivery_calculator, name="delivery_calculator"),
    path(
        "delivery-calculator/results/",
        views.delivery_calculator_results,
        name="delivery_calculator_results",
    ),
    path(
        "delivery-calculator/designer/",
        views.designer_delivery_estimate,
        name="designer_delivery_estimate",
    ),
    path("delivery-calculator/lookup/", views.zip_lookup, name="zip_lookup"),
]
