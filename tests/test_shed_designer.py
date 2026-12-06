import pytest
from django.contrib.auth.models import Group
from django.urls import reverse


@pytest.mark.django_db
def test_designer_public_but_crosscut_private(client):
    response = client.get("/designer/")
    assert response.status_code == 200
    assert b"data-designer-login" in response.content
    assert b"data-crosscut-link" not in response.content
    assert "no-store" in response.headers["Cache-Control"]
    assert client.get(reverse("home")).status_code == 302


@pytest.mark.django_db
def test_crosscut_links_require_group(client, django_user_model):
    user = django_user_model.objects.create_user(username="designer", password="test-pass")
    client.force_login(user)
    assert b"data-crosscut-link" not in client.get("/designer/").content
    user.groups.add(Group.objects.create(name="Designer staff"))
    response = client.get("/designer/")
    assert b"data-crosscut-link" in response.content
    assert b"data-designer-login" not in response.content


@pytest.mark.django_db
def test_login_returns_to_design(client, django_user_model):
    django_user_model.objects.create_user(username="designer", password="test-pass")
    target = "/designer/?view=top#d=example"
    response = client.post(
        reverse("login") + "?next=%2Fdesigner%2F",
        {"username": "designer", "password": "test-pass", "next": target},
    )
    assert response.status_code == 302
    assert response.url == target
