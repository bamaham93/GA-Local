from django.urls import path

from . import views

urlpatterns = [
    path("", views.webtools_index, name="webtools_index"),
    path("shed_calculations", views.shed_calculations, name="shed_calculations"),
    path("comparison/pdf/", views.webtools_comparison_pdf, name="webtools_comparison_pdf"),
]
