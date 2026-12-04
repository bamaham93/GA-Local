from django.urls import path

from . import views

urlpatterns = [
    path("active/", views.active_layers, name="maplayers_active_layers"),
]
