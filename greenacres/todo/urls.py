from django.urls import path
from .views import todo_index, cash_audit  # ✅ avoids alias + helps find typos

app_name = "todo"

urlpatterns = [
    path("", todo_index, name="todo_index"),
    path("cash-audit/", cash_audit, name="cash_audit"),
]
