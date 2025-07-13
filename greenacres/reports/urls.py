from django.urls import path
from . import views

urlpatterns = [
    path("sold/", views.sold_shed_report, name="sold_shed_report"),
]
