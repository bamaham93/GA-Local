from django.urls import path

from . import views

urlpatterns = [
    path("", views.designer, name="designer"),
]
