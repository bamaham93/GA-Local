from django.urls import path
from . import views

app_name = "todo"

urlpatterns = [
    path("", views.todo_index, name="todo_index"),
    path("cash-audit/", views.cash_audit, name="cash_audit"),
    # path("api/log/", views.api_log, name="api_log"),   # <-- this is the one
]
