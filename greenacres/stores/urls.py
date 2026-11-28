from django.urls import path

from pos.views import site_prep_pricing_management

from . import views

app_name = "management"

urlpatterns = [
    path("dashboard/", views.management_dashboard, name="dashboard"),
    path("revenue/", views.revenue_dashboard, name="revenue_dashboard"),
    path("time-cards/", views.time_card_hours, name="time_card_hours"),
    path(
        "site-prep-pricing/",
        site_prep_pricing_management,
        name="site_prep_pricing",
    ),
]

