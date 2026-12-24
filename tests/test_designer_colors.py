import asyncio
import copy
import json
from unittest.mock import patch

import pytest
from django.test import Client
from django.urls import reverse
from greenacres.designer_colors import color_definitions, resolve_catalog
from webtools.models import DesignerColorCatalog


def staff_client(django_user_model):
    client = Client()
    client.force_login(
        django_user_model.objects.create_user(username="palette-editor", is_staff=True)
    )
    return client


def payload(client, *keys):
    data = client.get(reverse("designer-colors")).json()
    rows = {c["id"]: c for c in data["colors"]}
    return {"revision": data["revision"], "colors": [rows[k] for k in keys]}


@pytest.mark.django_db
def test_palette_comes_from_shed_fields_with_unset_preview_values(
    client, django_user_model
):
    from inventory.models import Shed

    client.force_login(django_user_model.objects.create_user(username="reader"))
    colors = client.get(reverse("designer-colors")).json()["colors"]
    assert {c["id"] for c in colors} == {
        *(f"paint:{value}" for value, _ in Shed.Color.choices),
        *(f"roof:{value}" for value, _ in Shed.RoofingColor.choices),
    }
    assert all(c["hex"] is None for c in colors)
    for row in colors:
        assert row["use"]["roof"] == ("all" if row["id"].startswith("roof:") else "off")
    assert (
        not DesignerColorCatalog.objects.exists()
    )  # Reading/deploying does not seed/reset settings.


@pytest.mark.django_db
def test_values_and_shared_order_survive_fresh_page_load_and_new_choices(
    django_user_model,
):
    client = staff_client(django_user_model)
    data = payload(client, "paint:Clay", "paint:Whi")
    data["colors"][0]["hex"], data["colors"][1]["hex"] = "#aabbcc", "#fefefe"
    url = reverse("designer-colors")
    assert client.post(url, data, content_type="application/json").status_code == 200
    before = copy.deepcopy(DesignerColorCatalog.objects.get(pk=1).colors)
    for _ in range(3):
        page = Client().get(reverse("shed-designer"))
        assert [
            c["id"] for c in page.context["designer_color_catalog"]["colors"][:2]
        ] == ["paint:Clay", "paint:Whi"]
    definitions = color_definitions()
    definitions["paint:new"] = {
        **definitions["paint:Clay"],
        "id": "paint:new",
        "name": "New model color",
    }
    with patch(
        "greenacres.designer_colors.color_definitions", return_value=definitions
    ):
        response = client.get(url).json()
    assert response["colors"][-1]["id"] == "paint:new"
    assert response["colors"][0]["hex"] == "#aabbcc"
    assert DesignerColorCatalog.objects.get(pk=1).colors == before


@pytest.mark.django_db
def test_existing_legacy_database_palette_is_used_without_replacement():
    old = [
        {
            "name": " White ",
            "hex": "#123456",
            "use": dict.fromkeys(("siding", "trim", "roof", "door", "shutter"), "all"),
        }
    ]
    DesignerColorCatalog.objects.create(pk=1, colors=old)
    response = Client().get(reverse("shed-designer"))
    white = next(
        c
        for c in response.context["designer_color_catalog"]["colors"]
        if c["id"] == "paint:Whi"
    )
    assert white["hex"] == "#123456"
    assert DesignerColorCatalog.objects.get(pk=1).colors == old


@pytest.mark.django_db
def test_browser_recovery_fills_missing_values_without_overwriting_and_archives_unmatched(
    django_user_model,
):
    client = staff_client(django_user_model)
    url = reverse("designer-colors")
    data = payload(client, "paint:Whi")
    data["colors"][0]["hex"] = "#ffffff"
    assert client.post(url, data, content_type="application/json").status_code == 200
    old = [
        {
            "name": name,
            "hex": value,
            "use": {
                "siding": "all",
                "trim": "all",
                "roof": "off",
                "door": "all",
                "shutter": "all",
            },
        }
        for name, value in [
            ("White", "#111111"),
            ("Clay", "#abcdef"),
            ("Previous custom shade", "#987654"),
        ]
    ]
    response = client.post(url, {"legacy": old}, content_type="application/json")
    assert response.status_code == 200
    colors = {c["id"]: c for c in response.json()["colors"]}
    assert colors["paint:Whi"]["hex"] == "#ffffff"
    assert colors["paint:Clay"]["hex"] == "#abcdef"
    assert old[-1] in response.json()["legacy_colors"]
    before = DesignerColorCatalog.objects.get(pk=1).colors
    revision = response.json()["revision"]
    again = client.post(url, {"legacy": old}, content_type="application/json").json()
    assert again["revision"] == revision
    assert DesignerColorCatalog.objects.get(pk=1).colors == before


@pytest.mark.django_db
def test_stale_editor_cannot_overwrite_another_save(django_user_model):
    client = staff_client(django_user_model)
    stale = payload(client, "paint:Whi")
    fresh = copy.deepcopy(stale)
    fresh["colors"][0]["hex"] = "#123456"
    url = reverse("designer-colors")
    assert client.post(url, fresh, content_type="application/json").status_code == 200
    assert client.post(url, stale, content_type="application/json").status_code == 409
    assert client.get(url).json()["colors"][0]["hex"] == "#123456"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "invalid",
    [
        None,
        [],
        {"colors": []},
        {
            "colors": [
                {
                    "id": "paint:invented",
                    "hex": "#123456",
                    "use": dict.fromkeys(
                        ("siding", "trim", "roof", "door", "shutter"), "off"
                    ),
                }
            ]
        },
    ],
)
def test_invalid_input_never_changes_saved_values(django_user_model, invalid):
    client = staff_client(django_user_model)
    data = payload(client, "paint:Whi")
    data["colors"][0]["hex"] = "#abcdef"
    url = reverse("designer-colors")
    assert client.post(url, data, content_type="application/json").status_code == 200
    before = DesignerColorCatalog.objects.get(pk=1).colors
    assert (
        client.post(
            url, json.dumps(invalid), content_type="application/json"
        ).status_code
        == 400
    )
    assert DesignerColorCatalog.objects.get(pk=1).colors == before


@pytest.mark.django_db
def test_retired_choice_values_are_preserved_for_future_recovery(django_user_model):
    retired = {
        "id": "paint:retired",
        "hex": "#123456",
        "use": dict.fromkeys(("siding", "trim", "roof", "door", "shutter"), "off"),
    }
    DesignerColorCatalog.objects.create(pk=1, colors=[retired])
    client = staff_client(django_user_model)
    assert (
        client.post(
            reverse("designer-colors"),
            payload(client, "paint:Whi"),
            content_type="application/json",
        ).status_code
        == 200
    )
    assert retired in DesignerColorCatalog.objects.get(pk=1).colors


@pytest.mark.django_db
def test_public_palette_is_safe_and_management_requires_staff_and_csrf(
    django_user_model,
):
    client = staff_client(django_user_model)
    url = reverse("designer-colors")
    data = payload(client, "paint:Whi")
    data["colors"][0]["hex"] = "#abcdef"
    assert client.post(url, data, content_type="application/json").status_code == 200
    visitor = Client()
    page = visitor.get(reverse("shed-designer"))
    assert page.context["designer_color_catalog"]["colors"][0]["hex"] == "#abcdef"
    assert visitor.get(url).status_code == 302
    client.force_login(django_user_model.objects.create_user(username="ordinary"))
    assert client.post(url, data, content_type="application/json").status_code == 403
    assert client.delete(url).status_code == 405
    csrf = Client(enforce_csrf_checks=True)
    csrf.force_login(django_user_model.objects.get(username="palette-editor"))
    assert csrf.post(url, data, content_type="application/json").status_code == 403


@pytest.mark.django_db(transaction=True)
def test_browser_session_setup_works_with_an_active_event_loop():
    from e2e_tests.designer_helpers import designer_session_cookie

    async def active_browser_loop():
        return designer_session_cookie("browser-loop-staff", staff=True)

    reader = Client()
    reader.cookies["sessionid"] = asyncio.run(active_browser_loop())
    assert reader.get(reverse("designer-colors")).status_code == 200


def test_legacy_shared_custom_preview_matches_both_model_fields():
    stored = [
        {
            "name": "Custom",
            "hex": "#123456",
            "use": dict.fromkeys(("siding", "trim", "roof", "door", "shutter"), "all"),
        }
    ]
    rows = {c["id"]: c for c in resolve_catalog(stored)}
    assert rows["paint:custom"]["hex"] == "#123456"
    assert rows["roof:custom"]["hex"] == "#123456"


@pytest.mark.django_db
def test_recovery_fills_unset_hex_without_changing_explicit_availability(
    django_user_model,
):
    client = staff_client(django_user_model)
    data = payload(client, "paint:Whi")
    data["colors"][0]["use"]["siding"] = "off"
    data["colors"][0]["use"]["trim"] = "ned"
    url = reverse("designer-colors")
    assert client.post(url, data, content_type="application/json").status_code == 200
    legacy = [
        {
            "name": "White",
            "hex": "#123456",
            "use": dict.fromkeys(("siding", "trim", "roof", "door", "shutter"), "all"),
        }
    ]
    result = client.post(url, {"legacy": legacy}, content_type="application/json")
    assert result.status_code == 200
    white = next(c for c in result.json()["colors"] if c["id"] == "paint:Whi")
    assert white["hex"] == "#123456"
    assert white["use"] == data["colors"][0]["use"]
    assert white["siding_materials"] == ["vinyl", "paint"]


@pytest.mark.django_db
def test_material_and_roof_type_assignments_are_saved(django_user_model):
    client = staff_client(django_user_model)
    data = payload(client, "paint:Khaki", "paint:Clay", "roof:DBla", "roof:dwood")
    data["colors"][0]["siding_materials"] = ["vinyl", "paint"]
    url = reverse("designer-colors")
    response = client.post(url, data, content_type="application/json")
    assert response.status_code == 200
    saved = {
        row["id"]: row for row in response.json()["colors"]
    }
    assert saved["paint:Khaki"]["siding_materials"] == ["vinyl", "paint"]
    assert saved["paint:Clay"]["siding_materials"] == ["vinyl", "paint"]
    assert saved["roof:DBla"]["roof_types"] == ["shingles"]
    assert saved["roof:dwood"]["roof_types"] == ["metal"]
    stored = {row["id"]: row for row in DesignerColorCatalog.objects.get(pk=1).colors}
    assert stored["paint:Khaki"]["siding_materials"] == ["vinyl", "paint"]


def test_model_color_material_type_assignments():
    definitions = color_definitions()
    assert definitions["paint:Khaki"]["siding_materials"] == ["vinyl"]
    assert definitions["paint:Clay"]["siding_materials"] == ["vinyl", "paint"]
    assert definitions["paint:SStne"]["siding_materials"] == ["vinyl", "paint"]
    assert definitions["paint:BRed"]["siding_materials"] == ["paint"]
    assert definitions["roof:DBla"]["roof_types"] == ["shingles"]
    assert definitions["roof:dwood"]["roof_types"] == ["metal"]


@pytest.mark.django_db
def test_barn_red_returns_without_changing_other_saved_colors():
    from importlib import import_module

    from django.apps import apps

    migrate = import_module("webtools.migrations.0003_offer_barn_red").offer_barn_red
    off = dict.fromkeys(("siding", "trim", "door", "shutter"), "off")
    clay = {"id": "paint:Clay", "hex": "#aabbcc", "siding_materials": ["vinyl"]}
    red = {"id": "paint:BRed", "hex": None, "use": off, "siding_materials": []}

    def migrated(colors):
        DesignerColorCatalog.objects.update_or_create(pk=1, defaults={"colors": colors})
        migrate(apps, None)
        return DesignerColorCatalog.objects.get(pk=1).colors

    saved = migrated([clay, red])
    assert saved[0] == clay
    assert saved[1] == {
        **red,
        "hex": "#6e1f22",
        "use": {**off, "siding": "all"},
        "siding_materials": ["paint"],
    }
    assert migrated(saved) == saved
    # A shade someone already chose is kept.
    chosen = migrated([{"id": "paint:BRed", "hex": "#801010"}])[0]
    assert (chosen["hex"], chosen["siding_materials"]) == ("#801010", ["paint"])
    # Never saved, but other colors were.
    assert migrated([clay])[1]["hex"] == "#6e1f22"
    resolved = {row["id"]: row for row in resolve_catalog(migrated([clay]))}
    assert resolved["paint:BRed"]["use"]["siding"] == "all"
    # No saved settings: nothing is created.
    DesignerColorCatalog.objects.all().delete()
    migrate(apps, None)
    assert not DesignerColorCatalog.objects.exists()
