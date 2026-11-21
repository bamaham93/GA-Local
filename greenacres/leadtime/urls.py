from django.urls import path

from . import views

urlpatterns = [
    path("", views.leadtime_index, name="leadtime_index"),
    path(
        "manufacturers/<int:manufacturer_id>/next-order/",
        views.update_next_order_date,
        name="update_next_order_date",
    ),
]
