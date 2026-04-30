from django.urls import path

from . import views

app_name = "reference"

urlpatterns = [
    path("", views.index, name="index"),
    path("ebms/", views.ebms, name="ebms"),
    path("vendor-links/", views.vendor_links, name="vendor_links"),
    path("crosscut/", views.crosscut_overview, name="crosscut_overview"),
]
