from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="load_index"),
    path("index", views.index, name="load_index"),
    path("make_load", views.make_load, name="make_load"),
    path("loads/<int:load_id>/review/", views.review_load, name="review_load"),
    path("loads/", views.load_list, name="load_list"),
    path("assign/<int:shed_id>/<str:deck>/", views.reassign_shed, name="reassign_shed"),
]
