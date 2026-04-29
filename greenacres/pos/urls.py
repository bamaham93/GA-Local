from django.urls import path

from . import views

app_name = "pos"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("delivery-calculator/", views.delivery_calculator, name="delivery_calculator"),
]
