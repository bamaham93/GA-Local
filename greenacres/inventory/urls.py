from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("add_shed", views.add_shed, name='add_shed'),
    path("wishlist", views.wishlist, name='wishlist'),
    path("loads", views.loads, name="loads"),
]