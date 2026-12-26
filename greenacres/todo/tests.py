from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from stores.models import Store

from .models import CashAudit, Project, Task, TaskEvent

pytestmark = [pytest.mark.django_db, pytest.mark.fast]


@pytest.fixture
def work(client):
    store = Store.objects.create(name="Task North", code="task-north")
    other = Store.objects.create(name="Task South", code="task-south")
    user = User.objects.create_user("task-user", password="local-test-only")
    user.groups.add(Group.objects.create(name="Store: Task North"))
    client.force_login(user)
    return store, other, user


def task_data(**kwargs):
    return {
        "title": "Call vendor",
        "status": "waiting",
        "priority": 3,
        "next_action": "Ask for ETA",
        **kwargs,
    }


def test_authentication_required(client):
    for url in [
        "/todo/",
        "/todo/tasks/new/",
        "/todo/projects/new/",
        "/todo/cash-audit/",
    ]:
        assert client.get(url).status_code == 302


def test_create_edit_history_and_note(client, work):
    store, _, user = work
    response = client.post(
        f"/todo/tasks/new/?store={store.pk}",
        task_data(assignee=user.pk, customer_id="C123"),
    )
    assert response.status_code == 302
    task = Task.objects.get()
    assert task.store == store and task.created_by == user
    assert task.events.get().message == "Created task"
    assert client.get(response.url).status_code == 200
    response = client.post(
        reverse("todo:task_edit", args=[task.pk]),
        task_data(status="in_progress", next_action="Call tomorrow"),
    )
    assert response.status_code == 302
    assert "status: waiting → in_progress" in task.events.first().message
    assert (
        client.post(
            reverse("todo:task_detail", args=[task.pk]),
            {"note": "Vendor has not replied"},
        ).status_code
        == 302
    )
    assert task.events.first().message == "Vendor has not replied"
    assert TaskEvent.objects.filter(actor=user).count() == 3


@pytest.mark.parametrize("role", ["staff", "Management", "Admin"])
def test_roles_do_not_bypass_store_boundary(client, work, role):
    store, other, user = work
    if role == "staff":
        user.is_staff = True
        user.save()
    else:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    hidden = Task.objects.create(store=other, title="Private south")
    assert "Private south" not in client.get("/todo/").content.decode()
    assert client.get(f"/todo/?store={other.pk}").status_code == 404
    for name in ["task_detail", "task_edit"]:
        url = reverse(f"todo:{name}", args=[hidden.pk])
        assert client.get(url).status_code == 404
        assert client.post(url, task_data()).status_code == 404
    assert (
        client.post(f"/todo/tasks/new/?store={other.pk}", task_data()).status_code
        == 404
    )
    assert (
        client.post(
            f"/todo/projects/new/?store={other.pk}", {"name": "Hidden"}
        ).status_code
        == 404
    )


def test_forged_relationships_and_store_are_rejected(client, work):
    store, other, _ = work
    project = Project.objects.create(store=other, name="Hidden")
    parent = Task.objects.create(store=other, title="Hidden")
    outsider = User.objects.create_user("outsider")
    response = client.post(
        f"/todo/tasks/new/?store={store.pk}",
        task_data(
            project=project.pk, parent=parent.pk, assignee=outsider.pk, store=other.pk
        ),
    )
    assert response.status_code == 200
    assert {"project", "parent", "assignee"} <= set(response.context["form"].errors)
    assert Task.objects.count() == 1
    response = client.post(
        f"/todo/tasks/new/?store={store.pk}", task_data(store=other.pk)
    )
    assert response.status_code == 302
    assert Task.objects.exclude(pk=parent.pk).get().store == store


def test_queues_resurface_waiting_and_show_missing_actions(client, work):
    store, _, _ = work
    today = timezone.localdate()
    due = Task.objects.create(
        store=store,
        title="Waiting due",
        status="waiting",
        next_action="Call",
        follow_up_date=today,
    )
    overdue = Task.objects.create(
        store=store, title="Late", due_date=today - timedelta(days=1)
    )
    upcoming = Task.objects.create(
        store=store,
        title="Soon",
        follow_up_date=today + timedelta(days=2),
        next_action="Check",
    )
    unscheduled = Task.objects.create(
        store=store, title="Unscheduled", status="waiting", next_action="Call"
    )
    Task.objects.create(
        store=store, title="Closed", status="done", follow_up_date=today
    )

    def ids(queue):
        return {t.pk for t in client.get(f"/todo/?queue={queue}").context["page"]}

    assert ids("followup") == {due.pk}
    assert ids("overdue") == {overdue.pk}
    assert ids("waiting") == {due.pk, unscheduled.pk}
    assert ids("upcoming") == {upcoming.pk}
    assert ids("no_action") == {overdue.pk, unscheduled.pk}
    due.follow_up_date = today - timedelta(days=5)
    due.save()
    assert ids("followup") == {due.pk}


def test_project_creation_filter_and_mine(client, work):
    store, _, user = work
    assert (
        client.post(
            f"/todo/projects/new/?store={store.pk}",
            {"name": "Service", "category": "Customers"},
        ).status_code
        == 302
    )
    project = Project.objects.get()
    task = Task.objects.create(
        store=store,
        title="Repair door",
        project=project,
        assignee=user,
        customer_id="A123",
    )
    Task.objects.create(store=store, title="Unassigned")
    response = client.get(f"/todo/?mine=1&project={project.pk}&q=A123")
    assert list(response.context["page"]) == [task]
    assert (
        client.post(f"/todo/projects/new/?store={store.pk}", {"name": "Service"})
        .context["form"]
        .errors
    )


def test_subtask_completion_and_cycles(client, work):
    store, _, _ = work
    parent = Task.objects.create(store=store, title="Parent")
    child = Task.objects.create(store=store, title="Child", parent=parent)
    response = client.post(
        reverse("todo:task_edit", args=[parent.pk]), task_data(status="done")
    )
    assert "status" in response.context["form"].errors
    parent.parent = child
    with pytest.raises(ValidationError):
        parent.full_clean()
    child.status = "done"
    child.save()
    assert (
        client.post(
            reverse("todo:task_edit", args=[parent.pk]), task_data(status="done")
        ).status_code
        == 302
    )
    assert (
        client.get(f"/todo/tasks/new/?store={store.pk}&parent={child.pk}").status_code
        == 404
    )


def test_source_identity_is_unique_and_requires_pair(work):
    store, other, _ = work
    Task.objects.create(store=store, title="Manual one")
    Task.objects.create(store=store, title="Manual two")
    source = dict(source_kind="inventory.photo", source_key="shed:42")
    Task.objects.create(store=store, title="Photo", **source)
    Task.objects.create(store=other, title="Other store", **source)
    with pytest.raises(IntegrityError), transaction.atomic():
        Task.objects.create(store=store, title="Duplicate", **source)
    with pytest.raises(IntegrityError), transaction.atomic():
        Task.objects.create(store=store, title="Partial", source_key="42")


def test_notes_escape_html_and_reject_empty(client, work):
    store, _, _ = work
    task = Task.objects.create(store=store, title="<script>bad()</script>")
    url = reverse("todo:task_detail", args=[task.pk])
    assert client.post(url, {"note": " "}).status_code == 200
    assert task.events.count() == 0
    client.post(url, {"note": "<script>bad()</script>"})
    html = client.get(url).content.decode()
    assert "<script>bad()</script>" not in html
    assert "&lt;script&gt;" in html


def test_no_store_is_empty_and_inactive_store_is_denied(client, work):
    store, _, user = work
    store.active = False
    store.save()
    assert "No active store" in client.get("/todo/").content.decode()
    assert client.get(f"/todo/?store={store.pk}").status_code == 404


def test_cash_audit_route_still_saves(client, work):
    response = client.post(
        "/todo/cash-audit/",
        {"denom[]": ["10"], "count[]": ["2"], "ebms_balance": "15.00"},
    )
    assert response.status_code == 200
    audit = CashAudit.objects.get()
    assert audit.total == Decimal("20.00")
    assert audit.difference == Decimal("5.00")


def test_rendered_form_labels_and_choices(client, work):
    from bs4 import BeautifulSoup

    store, _, _ = work
    for path, labels in [
        ("projects/new/", {"name": "Name:", "category": "Category:"}),
        (
            "tasks/new/",
            {
                "title": "Title:",
                "project": "Project:",
                "status": "Status:",
                "next_action": "Next action:",
                "waiting_on": "Waiting on:",
                "follow_up_date": "Follow up date:",
            },
        ),
    ]:
        soup = BeautifulSoup(
            client.get(f"/todo/{path}?store={store.pk}").content, "html.parser"
        )
        for field, label in labels.items():
            assert (
                soup.find("label", attrs={"for": f"id_{field}"}).get_text(strip=True)
                == label
            )
            assert soup.find(id=f"id_{field}") is not None
        if path == "tasks/new/":
            options = {
                option["value"]: option.get_text()
                for option in soup.select("#id_status option")
            }
            assert options["waiting"] == "Waiting"
            assert options["done"] == "Done"
