from django.urls import path

from .views import cash_audit, todo_index  # ✅ avoids alias + helps find typos

app_name = "todo"

urlpatterns = [
    path("", todo_index, name="todo_index"),
    path("cash-audit/", cash_audit, name="cash_audit"),
]
