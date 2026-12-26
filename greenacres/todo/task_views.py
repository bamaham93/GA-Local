from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import Project, Task, TaskEvent
from .task_forms import ProjectForm, TaskForm
from .work import task_stores


def selected_store(request):
    stores = task_stores(request.user)
    store_id = request.GET.get("store")
    if store_id:
        if not store_id.isdecimal():
            raise Http404("Unknown store")
        return stores, get_object_or_404(stores, pk=store_id)
    from stores.helpers import get_default_store

    default = get_default_store(request.user)
    return stores, (
        stores.filter(pk=default.pk).first()
        if default and stores.filter(pk=default.pk).exists()
        else stores.first()
    )


@login_required
def dashboard(request):
    stores, store = selected_store(request)
    today = timezone.localdate()
    tasks = (
        Task.objects.filter(store=store).select_related("project", "assignee", "parent")
        if store
        else Task.objects.none()
    )
    active = tasks.exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
    filters = {
        "all": Q(),
        "overdue": Q(due_date__lt=today),
        "today": Q(due_date=today),
        "followup": Q(follow_up_date__lte=today),
        "waiting": Q(status=Task.Status.WAITING),
        "upcoming": Q(
            follow_up_date__gt=today, follow_up_date__lte=today + timedelta(days=7)
        ),
        "no_action": Q(next_action="")
        | Q(status=Task.Status.WAITING, follow_up_date__isnull=True),
    }
    labels = {
        "all": "All open",
        "overdue": "Overdue",
        "today": "Due today",
        "followup": "Follow-up due",
        "waiting": "Waiting",
        "upcoming": "Follow-ups next 7 days",
        "no_action": "Needs next action",
    }
    queue = request.GET.get("queue", "all")
    if queue not in filters and queue != "closed":
        return HttpResponseBadRequest("Unknown task queue")
    counts = [
        {"key": key, "label": labels[key], "count": active.filter(query).count()}
        for key, query in filters.items()
    ]
    selected = (
        tasks.filter(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
        if queue == "closed"
        else active.filter(filters[queue])
    )
    project_id = request.GET.get("project", "")
    if project_id:
        if not project_id.isdecimal():
            raise Http404("Unknown project")
        project = get_object_or_404(Project.objects.filter(store=store), pk=project_id)
        selected = selected.filter(project=project)
    mine = request.GET.get("mine") == "1"
    if mine:
        selected = selected.filter(assignee=request.user)
    search = request.GET.get("q", "").strip()
    if search:
        selected = selected.filter(
            Q(title__icontains=search)
            | Q(customer_id__icontains=search)
            | Q(next_action__icontains=search)
        )
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request,
        "todo/dashboard.html",
        {
            "stores": stores,
            "store": store,
            "queues": counts,
            "queue": queue,
            "page": Paginator(selected, 40).get_page(request.GET.get("page")),
            "projects": Project.objects.filter(store=store),
            "project_id": project_id,
            "mine": mine,
            "search": search,
            "today": today,
            "params": params.urlencode(),
        },
    )


@login_required
def project_create(request):
    stores, store = selected_store(request)
    if store is None:
        return redirect("todo:todo_index")
    form = ProjectForm(request.POST or None, instance=Project(store=store))
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect(reverse("todo:todo_index") + f"?store={store.pk}")
    return render(
        request,
        "todo/work_form.html",
        {"form": form, "store": store, "heading": "New project"},
    )


@login_required
@transaction.atomic
def task_edit(request, pk=None):
    task = (
        get_object_or_404(
            Task.objects.select_for_update().filter(
                store__in=task_stores(request.user)
            ),
            pk=pk,
        )
        if pk
        else None
    )
    if task:
        store = task.store
    else:
        _, store = selected_store(request)
    if store is None:
        return redirect("todo:todo_index")
    instance = task or Task(store=store, created_by=request.user)
    before = (
        {name: str(getattr(instance, name)) for name in TaskForm.Meta.fields}
        if task
        else {}
    )
    initial = {}
    if not task and request.GET.get("parent"):
        parent = get_object_or_404(
            Task, pk=request.GET["parent"], store=store, parent=None
        )
        initial = {"parent": parent, "project": parent.project}
    form = TaskForm(
        request.POST or None, store=store, instance=instance, initial=initial
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        changes = (
            [
                f"{name.replace('_', ' ')}: {before.get(name) or '—'} → {getattr(saved, name) or '—'}"
                for name in form.changed_data
            ]
            if task
            else []
        )
        if not task or changes:
            TaskEvent.objects.create(
                task=saved,
                actor=request.user,
                message=(
                    "Created task" if not task else "Updated\n" + "\n".join(changes)
                ),
            )
        return redirect("todo:task_detail", pk=saved.pk)
    return render(
        request,
        "todo/work_form.html",
        {
            "form": form,
            "store": store,
            "heading": "Edit task" if task else "New task",
            "task": task,
        },
    )


@login_required
@transaction.atomic
def task_detail(request, pk):
    task = get_object_or_404(
        Task.objects.select_related("store", "project", "assignee", "parent").filter(
            store__in=task_stores(request.user)
        ),
        pk=pk,
    )
    error = ""
    if request.method == "POST":
        note = request.POST.get("note", "").strip()
        if not note or len(note) > 5000:
            error = "Enter a note of 1–5000 characters."
        else:
            TaskEvent.objects.create(task=task, actor=request.user, message=note)
            return redirect("todo:task_detail", pk=pk)
    return render(
        request,
        "todo/task_detail.html",
        {
            "task": task,
            "events": task.events.select_related("actor"),
            "subtasks": task.subtasks.all(),
            "error": error,
        },
    )
