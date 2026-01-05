from django.urls import path

from . import views

urlpatterns = [
    path("", views.webtools_index, name="webtools_index"),
    path("calendar_formatter", views.calendar_formatter, name="calendar_formatter"),
    path("shed_calculations", views.shed_calculations, name="shed_calculations"),
]
