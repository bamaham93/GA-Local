from django.urls import path

from . import views

urlpatterns = [
    path("", views.webtools_index, name="webtools_index"),
    # path("/", views.webtools_index, name="webtools_index")
]