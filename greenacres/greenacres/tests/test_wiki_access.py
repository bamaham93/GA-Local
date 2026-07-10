import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.sites.models import Site
from django.test import Client
from wiki.models import URLPath

from greenacres import wiki_permissions


def create_wiki_root(user):
    return URLPath.create_root(
        site=Site.objects.get_current(),
        title="CrossCut Knowledge Base",
        content="Internal procedures",
        user=user,
    )


@pytest.mark.django_db
def test_wiki_routes_use_crosscut_login_for_anonymous_users():
    client = Client(HTTP_HOST="localhost")

    response = client.get("/wiki/")

    assert response.status_code == 302
    assert response["Location"] == "/accounts/login/?next=/wiki/"


@pytest.mark.django_db
def test_wiki_routes_are_available_for_authenticated_non_staff_users():
    user = get_user_model().objects.create_user(
        username="limited", password="pw", is_staff=False
    )
    staff_user = get_user_model().objects.create_user(
        username="wiki-root", password="pw", is_staff=True
    )
    create_wiki_root(staff_user)
    client = Client(HTTP_HOST="localhost")
    client.force_login(user)

    response = client.get("/wiki/_search/?q=delivery")

    assert response.status_code == 200


@pytest.mark.django_db
def test_staff_users_can_reach_wiki_routes():
    user = get_user_model().objects.create_user(
        username="staff", password="pw", is_staff=True
    )
    create_wiki_root(user)
    client = Client(HTTP_HOST="localhost")
    client.force_login(user)

    response = client.get("/wiki/_search/?q=delivery")

    assert response.status_code == 200


@pytest.mark.django_db
def test_article_pages_show_a_permission_aware_wiki_tree():
    manager = get_user_model().objects.create_user(
        username="tree-manager", password="pw", is_staff=True, is_superuser=True
    )
    reader = get_user_model().objects.create_user(
        username="tree-reader", password="pw", is_staff=True
    )
    root = create_wiki_root(manager)
    URLPath.create_urlpath(
        root,
        "delivery",
        title="Delivery Access Requirements",
        content="How to prepare for delivery.",
        user=manager,
    )

    client = Client(HTTP_HOST="localhost")
    client.force_login(reader)

    response = client.get("/wiki/")

    assert response.status_code == 200
    assert b"Wiki pages" in response.content
    assert b"CrossCut Knowledge Base" in response.content
    assert b"Delivery Access Requirements" in response.content
    assert b"Browse This Level" in response.content
    assert b"New Child Article" not in response.content


@pytest.mark.django_db
def test_wiki_user_dropdown_links_admin_for_superusers_only():
    superuser = get_user_model().objects.create_user(
        username="wiki-admin",
        password="pw",
        is_staff=True,
        is_superuser=True,
    )
    staff_user = get_user_model().objects.create_user(
        username="wiki-staff",
        password="pw",
        is_staff=True,
    )
    create_wiki_root(superuser)
    client = Client(HTTP_HOST="localhost")

    client.force_login(staff_user)
    staff_response = client.get("/wiki/")
    assert staff_response.status_code == 200
    assert b'href="/admin/"' not in staff_response.content

    client.force_login(superuser)
    admin_response = client.get("/wiki/")
    assert admin_response.status_code == 200
    assert b'href="/admin/"' in admin_response.content


@pytest.mark.django_db
def test_wiki_navbar_links_crosscut_then_wiki_home_then_about():
    user = get_user_model().objects.create_user(
        username="wiki-nav", password="pw", is_staff=True
    )
    create_wiki_root(user)
    client = Client(HTTP_HOST="localhost")
    client.force_login(user)

    response = client.get("/wiki/")

    assert response.status_code == 200
    content = response.content
    crosscut_index = content.index(b">CrossCut<")
    wiki_home_index = content.index(b">Wiki Home<")
    about_index = content.index(b">About<")
    assert crosscut_index < wiki_home_index < about_index
    assert b'href="/"' in content
    assert b'href="/wiki/"' in content


@pytest.mark.django_db
def test_wiki_role_mapping_allows_expected_staff_actions():
    User = get_user_model()
    managers = Group.objects.create(name="Managers")
    editors = Group.objects.create(name="Wiki Editors")
    staff = Group.objects.create(name="Staff")

    manager = User.objects.create_user("manager", is_staff=True)
    manager.groups.add(managers)
    editor = User.objects.create_user("editor", is_staff=True)
    editor.groups.add(editors)
    reader = User.objects.create_user("reader", is_staff=True)
    reader.groups.add(staff)
    limited = User.objects.create_user("limited-role", is_staff=False)
    limited.groups.add(staff)

    assert wiki_permissions.can_read(None, manager)
    assert wiki_permissions.can_write(None, manager)
    assert wiki_permissions.can_delete(None, manager)

    assert wiki_permissions.can_read(None, editor)
    assert wiki_permissions.can_write(None, editor)
    assert not wiki_permissions.can_delete(None, editor)

    assert wiki_permissions.can_read(None, reader)
    assert not wiki_permissions.can_write(None, reader)
    assert not wiki_permissions.can_delete(None, reader)

    assert wiki_permissions.can_read(None, limited)
    assert not wiki_permissions.can_write(None, limited)


@pytest.mark.django_db
def test_article_menu_only_shows_actions_allowed_for_role():
    User = get_user_model()
    managers = Group.objects.create(name="Managers")
    editors = Group.objects.create(name="Wiki Editors")

    manager = User.objects.create_user("article-manager", is_staff=True)
    manager.groups.add(managers)
    editor = User.objects.create_user("article-editor", is_staff=True)
    editor.groups.add(editors)
    reader = User.objects.create_user("article-reader", is_staff=False)
    create_wiki_root(manager)

    client = Client(HTTP_HOST="localhost")

    client.force_login(reader)
    reader_response = client.get("/wiki/")
    assert reader_response.status_code == 200
    assert b"View Source" in reader_response.content
    assert b"Edit" not in reader_response.content
    assert b"New Child" not in reader_response.content
    assert b"Settings" not in reader_response.content
    assert b"Move" not in reader_response.content
    assert b"Delete" not in reader_response.content

    client.force_login(editor)
    editor_response = client.get("/wiki/")
    assert editor_response.status_code == 200
    assert b"Edit" in editor_response.content
    assert b"New Child" in editor_response.content
    assert b"Settings" not in editor_response.content
    assert b"Move" not in editor_response.content
    assert b"Delete" not in editor_response.content

    client.force_login(manager)
    manager_response = client.get("/wiki/")
    assert manager_response.status_code == 200
    assert b"Edit" in manager_response.content
    assert b"New Child" in manager_response.content
    assert b"Settings" in manager_response.content
    assert b"Move" in manager_response.content
    assert b"Delete" in manager_response.content
