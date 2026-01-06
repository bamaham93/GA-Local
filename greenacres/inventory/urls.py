from django.urls import path

from . import views
from .views_search import search_sheds

urlpatterns = [
    path("", views.home, name="home"),
    path("search", search_sheds, name="search_sheds"),
    path("add_shed", views.add_shed, name="add_shed"),
    path("wishlist", views.wishlist, name="wishlist"),
    path("loads", views.loads, name="loads"),
    path("edit_shed/<str:serial_number>", views.edit_shed, name="edit_shed"),
    path("delete_shed<str:serial_number>", views.delete_shed, name="delete_shed"),
    path("to_order/<str:serial_number>", views.to_order, name="to_order"),
    path("ordered_shed/<str:serial_number>", views.ordered_shed, name="ordered_shed"),
    path("sold_sheds", views.sold_sheds, name="sold_sheds"),
    path("sell_shed/<str:serial_number>", views.sell_shed, name="sell_shed"),
    path(
        "send_email_test/<str:serial_number>",
        views.send_me_an_email,
        name="send_email_test",
    ),
    # path('create_buildsheet/<str:serial_number>', views.create_shed_buildsheet, name='create_buildsheet'),
    path("filled_form/<str:serial_number>", views.filled_form, name="filled_form"),
    # path('filled_form', views.filled_form, name='filled_form')
    path("shed_report", views.shed_report, name="shed_report"),
    path(
        "inventory/review/<str:serial>/",
        views.mark_shed_reviewed,
        name="mark_shed_reviewed",
    ),
    path("sheds/<str:serial_number>/receive/", views.receive_shed, name="receive_shed"),
]
