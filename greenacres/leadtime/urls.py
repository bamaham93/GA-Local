from django.urls import path

from . import views

urlpatterns = [
    path("", views.leadtime_index, name="leadtime_index"),
]
