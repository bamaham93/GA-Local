import copy
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from pos import zcta
from pos.models import (
    DeliveryPriceGroup,
    SitePrepType,
    ZipDeliveryRate,
    ZipSitePrepSurcharge,
)

FIXTURE = Path(__file__).resolve().parents[2] / "pos/fixtures/zcta_test.geojson"
pytestmark = [pytest.mark.django_db, pytest.mark.fast]


@pytest.fixture
def editor(client):
    user = User.objects.create_user("zip-editor")
    user.groups.add(Group.objects.get_or_create(name="Management")[0])
    client.force_login(user)
    old = DeliveryPriceGroup.objects.create(name="Old", wide_10_12="97.00")
    new = DeliveryPriceGroup.objects.create(name="New", wide_10_12="123.00")
    for zip_code in ("30064", "28903", "00501"):
        ZipDeliveryRate.objects.create(zip_code=zip_code, delivery_price_group=old)
    return client, user, old, new


def preview(client, group, zips):
    return client.post(
        reverse("webtools_zip_delivery_map"),
        {"action": "preview", "zips": zips, "group": group.pk},
    )


def save(client, response):
    return client.post(
        reverse("webtools_zip_delivery_map"),
        {"action": "save", "token": response.context["token"]},
    )


def test_save_batch_only_changes_delivery_and_pos_uses_existing_price(editor):
    client, _, old, new = editor
    prep = SitePrepType.objects.create(
        code="gravel-test", name="Test", base_price=1, price_per_square_foot=1
    )
    rate = ZipDeliveryRate.objects.get(zip_code="28903")
    override = ZipSitePrepSurcharge.objects.create(
        zip_delivery_rate=rate, site_prep_type=prep, surcharge=11, is_override=True
    )
    before_groups = list(DeliveryPriceGroup.objects.values())
    before_override = list(ZipSitePrepSurcharge.objects.values())
    response = preview(client, new, ["30064", "28903"])
    assert response.status_code == 200
    assert (
        list(ZipDeliveryRate.objects.values_list("delivery_price_group_id", flat=True))
        == [old.pk] * 3
    )
    assert save(client, response).status_code == 302
    assert list(
        ZipDeliveryRate.objects.filter(delivery_price_group=new).values_list(
            "zip_code", flat=True
        )
    ) == ["28903", "30064"]
    assert set(
        ZipDeliveryRate.objects.values_list("site_prep_price_group_id", flat=True)
    ) == {old.pk}
    assert list(DeliveryPriceGroup.objects.values()) == before_groups
    assert list(ZipSitePrepSurcharge.objects.values()) == before_override
    override.refresh_from_db()
    assert override.surcharge == 11
    assert b"123.00" in client.get(reverse("pos:zip_lookup"), {"zip": "28903"}).content
    page = client.get(reverse("webtools_zip_delivery_map"))
    assert (
        next(r for r in page.context["map_rows"] if r["zip"] == "28903")["group"]
        == new.pk
    )
    assert b"ZIP Delivery Groups" in client.get(reverse("pos:dashboard")).content


def test_single_leading_zero_and_cancel(editor):
    client, _, old, new = editor
    response = preview(client, new, ["00501"])
    client.get(reverse("webtools_zip_delivery_map"))  # Cancel/reload performs no write.
    assert ZipDeliveryRate.objects.get(zip_code="00501").delivery_price_group == old
    assert save(client, response).status_code == 302
    assert ZipDeliveryRate.objects.get(zip_code="00501").delivery_price_group == new


@pytest.mark.parametrize("zips", [[], ["30064", "99999"], ["30064", "30064"]])
def test_invalid_batch_is_atomic(editor, zips):
    client, _, old, new = editor
    assert preview(client, new, zips).status_code == 400
    assert not ZipDeliveryRate.objects.exclude(delivery_price_group=old).exists()


def test_stale_batch_rolls_back_first_write(editor):
    client, _, old, new = editor
    response = preview(client, new, ["00501", "30064"])
    ZipDeliveryRate.objects.filter(zip_code="30064").update(delivery_price_group=new)
    assert save(client, response).status_code == 400
    assert ZipDeliveryRate.objects.get(zip_code="00501").delivery_price_group == old


def test_invalid_group_and_tampered_token(editor):
    client, _, old, _ = editor
    assert (
        client.post(
            reverse("webtools_zip_delivery_map"),
            {"action": "preview", "zips": ["30064"], "group": "-1"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            reverse("webtools_zip_delivery_map"),
            {"action": "save", "token": "tampered"},
        ).status_code
        == 400
    )
    assert not ZipDeliveryRate.objects.exclude(delivery_price_group=old).exists()


def test_permissions_all_endpoints(editor):
    client, user, _, new = editor
    urls = [
        reverse("webtools_zip_delivery_map"),
        reverse("webtools_zip_delivery_boundaries"),
    ]
    rate = ZipDeliveryRate.objects.get(zip_code="30064")
    urls.extend(
        [
            reverse("delivery_zip_detail", args=[rate.pk]),
            reverse("delivery_group_detail", args=[rate.delivery_price_group_id]),
        ]
    )
    response = preview(client, new, ["30064"])
    assert b"Marietta, GA" in client.get(urls[2]).content
    assert b"97.00" in client.get(urls[3]).content
    user.groups.clear()
    user.is_staff = True
    user.save()
    user.user_permissions.add(Permission.objects.get(codename="change_zipdeliveryrate"))
    assert save(client, response).status_code == 403
    assert b"ZIP Delivery Groups" not in client.get(reverse("pos:dashboard")).content
    for url in urls:
        assert client.get(url).status_code == 403
    assert preview(client, new, ["30064"]).status_code == 403
    user.is_superuser = True
    user.save()
    for url in urls:
        assert client.get(url).status_code == 403
    client.logout()
    for url in urls:
        assert client.get(url).status_code == 302


def test_geometry_multipart_intersections_and_unmatched():
    metadata, rows = zcta.validate(json.loads(FIXTURE.read_text()))
    assert rows["30064"].num_geom == 2
    assert set(zcta.intersect(rows, (-84.51, 33.89, -84.44, 33.96))) == {"30064"}
    assert not zcta.intersect(rows, (0, 0, 1, 1))
    assert "28903" not in rows
    assert "00501" in rows
    assert zcta.geojson(rows)["features"][0]["geometry"]["type"] == "MultiPolygon"
    assert metadata["release"] == "offline-fixture-v1"


@pytest.mark.parametrize(
    "change", ["numeric", "duplicate", "invalid", "line", "projected", "metadata"]
)
def test_reject_invalid_geometry_and_metadata(change):
    data = json.loads(FIXTURE.read_text())
    if change == "numeric":
        data["features"][0]["properties"]["zip"] = 30064
    if change == "duplicate":
        data["features"].append(copy.deepcopy(data["features"][0]))
    if change == "invalid":
        data["features"][0]["geometry"] = {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]],
        }
    if change == "line":
        data["features"][0]["geometry"] = {
            "type": "LineString",
            "coordinates": [[0, 0], [1, 1]],
        }
    if change == "projected":
        data["crs"] = {"type": "name", "properties": {"name": "EPSG:3857"}}
    if change == "metadata":
        data.pop("metadata")
    with pytest.raises(ValueError):
        zcta.validate(data)


def test_boundaries_disabled_refresh_or_missing_geos_never_changes_pricing(
    editor, tmp_path, request
):
    client, _, old, _ = editor
    before = list(ZipDeliveryRate.objects.values())
    with override_settings(ZCTA_BOUNDARY_FILE=""):
        assert (
            client.get(reverse("webtools_zip_delivery_boundaries")).status_code == 503
        )
        assert client.get(reverse("webtools_zip_delivery_map")).status_code == 200
        assert (
            client.get(reverse("pos:zip_lookup"), {"zip": "28903"}).status_code == 200
        )
    with override_settings(ZCTA_BOUNDARY_FILE=str(FIXTURE)):
        response = client.get(
            reverse("webtools_zip_delivery_boundaries"), {"bbox": "-85,33,-84,35"}
        )
        assert response.status_code == 200
        assert response.json()["features"][0]["properties"]["zip"] == "30064"
        assert (
            client.get(
                reverse("webtools_zip_delivery_boundaries"), {"bbox": "nan,0,1,1"}
            ).status_code
            == 400
        )
    artifact = tmp_path / "boundaries.geojson"
    call_command("prepare_zcta_boundaries", input=str(FIXTURE), output=str(artifact))
    with override_settings(ZCTA_BOUNDARY_FILE=str(artifact)):
        assert (
            client.get(reverse("webtools_zip_delivery_boundaries")).status_code == 200
        )
        artifact.write_text("invalid")
        assert (
            client.get(reverse("webtools_zip_delivery_boundaries")).status_code == 503
        )
    request.addfinalizer(zcta.geometry_backend.cache_clear)
    zcta.geometry_backend.cache_clear()
    with patch.dict("sys.modules", {"django.contrib.gis.geos": None}):
        with pytest.raises(ValueError):
            zcta.geometry({"type": "Polygon", "coordinates": []})
        _, portable = zcta.validate(json.loads(FIXTURE.read_text()))
        assert "30064" in zcta.intersect(portable, (-85, 33, -84, 35))
        assert (
            zcta.geojson(portable)["features"][0]["geometry"]["type"] == "MultiPolygon"
        )
        assert (
            client.get(reverse("pos:zip_lookup"), {"zip": "28903"}).status_code == 200
        )
    assert list(ZipDeliveryRate.objects.values()) == before


def test_boundaries_detail_is_compressed_and_simplified_once(editor):
    client, _, _, _ = editor
    url = reverse("webtools_zip_delivery_boundaries")
    query = {"bbox": "-84.7,33.8,-84.4,34.1"}
    zcta._shape_json.cache_clear()
    fine = client.get(url, query)
    assert fine.json()["metadata"]["release"]
    simplified = zcta._shape_json.cache_info().misses
    assert simplified == len(fine.json()["features"]) > 1
    assert client.get(url, query).content == fine.content
    assert zcta._shape_json.cache_info().misses == simplified

    coarse = client.get(url, {**query, "detail": "coarse"})
    assert len(coarse.content) < len(fine.content) / 2
    for response in (fine, coarse):
        features = response.json()["features"]
        assert len(features) == simplified
        assert all(f["geometry"]["coordinates"] for f in features)
    marietta = next(
        f for f in coarse.json()["features"] if f["properties"]["zip"] == "30064"
    )
    assert marietta["properties"]["place"] == "Marietta, GA"

    packed = client.get(url, query, headers={"Accept-Encoding": "gzip"})
    assert packed.headers["Content-Encoding"] == "gzip"
    assert len(packed.content) < len(fine.content) / 2
    assert client.get(url, {**query, "detail": "other"}).status_code == 400


def test_preparation_explicit_repair_records_provenance_and_keeps_multipart(tmp_path):
    data = json.loads(FIXTURE.read_text())
    data["features"][0]["geometry"] = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [1, 1], [1, 0], [0, 1], [0, 0]]],
    }
    source = tmp_path / "invalid.geojson"
    source.write_text(json.dumps(data))
    output = tmp_path / "prepared.geojson"
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("prepare_zcta_boundaries", input=str(source), output=str(output))
    assert not output.exists()
    call_command(
        "prepare_zcta_boundaries",
        input=str(source),
        output=str(output),
        repair_invalid=True,
    )
    artifact = json.loads(output.read_text())
    metadata, rows = zcta.validate(artifact)
    assert rows["30064"].geom_type == "MultiPolygon"
    assert rows["30064"].num_geom == 2
    assert metadata["repairs"][0]["zip"] == "30064"
    assert len(metadata["repair_input_sha256"]) == 64


def test_failed_preparation_preserves_existing_artifact(tmp_path):
    source = tmp_path / "bad.geojson"
    source.write_text('{"type":"FeatureCollection","features":[]}')
    output = tmp_path / "existing.geojson"
    output.write_text("keep existing release")
    from django.core.management.base import CommandError

    with pytest.raises(CommandError):
        call_command("prepare_zcta_boundaries", input=str(source), output=str(output))
    assert output.read_text() == "keep existing release"


def test_custom_and_group_delivery_prices(editor):
    from api.offline_reference import build_delivery

    client, _, old, new = editor
    rate = ZipDeliveryRate.objects.get(zip_code="30064")
    url = reverse("delivery_zip_detail", args=[rate.pk])
    group_url = reverse("delivery_group_detail", args=[old.pk])
    prices = {k: "" for _, k in old.price_fields()}
    prices.update(
        wide_10_12="45.67",
        mule_delivery="0",
        version=client.get(url).context["version"],
    )
    assert client.post(url, prices).status_code == 302
    assert client.post(url, prices).status_code == 400
    assert b"45.67" in client.get(reverse("pos:zip_lookup"), {"zip": "30064"}).content
    snapshot = build_delivery()
    key = str(snapshot["zips"]["30064"]["group"])
    assert snapshot["groups"][key]["prices_cents"]["wide_10_12"] == 4567
    prices.update(
        wide_10_12="78",
        mule_delivery="5",
        version=client.get(group_url).context["version"],
    )
    review = client.post(group_url, prices)
    assert len(review.context["exceptions"]) == 2
    prices.update(
        action="save",
        approval=review.context["approval"],
        clear=json.dumps([f"{rate.pk}:wide_10_12"]),
    )
    assert client.post(group_url, prices).status_code == 302
    rate.refresh_from_db()
    assert rate.delivery_price("wide_10_12") == 78
    assert rate.delivery_price("mule_delivery") == 0
    move = preview(client, new, ["30064"])
    assert len(move.context["exceptions"]) == 1
    assert (
        client.post(
            reverse("webtools_zip_delivery_map"),
            {
                "action": "save",
                "token": move.context["token"],
                "clear": json.dumps([f"{rate.pk}:mule_delivery"]),
            },
        ).status_code
        == 302
    )
    rate.refresh_from_db()
    assert rate.delivery_overrides_cents == {}
    assert rate.delivery_price("wide_10_12") == 123


@override_settings(ZCTA_BOUNDARY_FILE=str(FIXTURE))
def test_lasso_includes_all_parts_by_default(editor):
    client, user, _, _ = editor
    url = reverse("delivery_lasso")
    points = [[-84.61, 33.89], [-84.54, 33.89], [-84.54, 33.96], [-84.61, 33.96]]

    def draw(**kwargs):
        return client.post(
            url, {"points": points, **kwargs}, content_type="application/json"
        )

    assert draw().json()["zips"] == []
    assert draw(mode="greedy").json()["zips"] == ["30064"]
    points[1][0] = points[2][0] = -84.44
    assert draw().json()["zips"] == ["30064"]
    assert draw(points=points[:2]).status_code == 400
    user.groups.clear()
    assert draw().status_code == 403


@pytest.mark.parametrize("portable", [False, True])
def test_bundled_marietta_layer_and_lasso(editor, portable):
    client, _, _, _ = editor
    with patch.dict(
        "sys.modules", {"django.contrib.gis.geos": None} if portable else {}
    ):
        zcta._load.cache_clear()
        zcta.geometry_backend.cache_clear()
        try:
            response = client.get(
                reverse("webtools_zip_delivery_boundaries"),
                {"bbox": "-84.7,33.8,-84.4,34.1"},
            )
            assert response.status_code == 200
            codes = {f["properties"]["zip"] for f in response.json()["features"]}
            assert {"30064", "30060"} <= codes
            result = client.post(
                reverse("delivery_lasso"),
                {"points": [[-85, 33], [-84, 33], [-84, 35], [-85, 35]]},
                content_type="application/json",
            )
            assert "30064" in result.json()["zips"]
            assert zcta.geometry_backend.cache_info().misses == 1
            if portable:
                assert zcta.geometry_backend()[0] == "Shapely"
        finally:
            zcta.geometry_backend.cache_clear()
            zcta._load.cache_clear()
