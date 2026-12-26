from django.urls import path

from .task_views import dashboard, project_create, task_detail, task_edit
from .views import cash_audit

app_name = "todo"

urlpatterns = [
    path("", dashboard, name="todo_index"),
    path("projects/new/", project_create, name="project_create"),
    path("tasks/new/", task_edit, name="task_create"),
    path("tasks/<int:pk>/", task_detail, name="task_detail"),
    path("tasks/<int:pk>/edit/", task_edit, name="task_edit"),
    path("cash-audit/", cash_audit, name="cash_audit"),
]
