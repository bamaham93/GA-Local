from django.urls import path

from . import views

app_name = "lot"

urlpatterns = [
    path("move-requests/", views.move_request_list, name="move_request_list"),
    path(
        "move-requests/create/",
        views.move_request_create,
        name="move_request_create",
    ),
    path(
        "move-requests/<int:pk>/",
        views.move_request_detail,
        name="move_request_detail",
    ),
    path(
        "move-requests/history/",
        views.move_request_history,
        name="move_request_history",
    ),
    path(
        "sheds/<int:shed_id>/move-history/",
        views.shed_move_history,
        name="shed_move_history",
    ),
]
