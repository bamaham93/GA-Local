"""Load Review's real-shapes view draws the planned load with the Designer's models."""

import re
from io import BytesIO
from urllib.parse import parse_qs

import pytest
from inventory.designer_layout import to_legacy
from inventory.models import (
    FloorplanPlacement,
    NotificationDelivery,
    Shed,
    ShedOption,
    ShedOptionAssignment,
    TruckLoad,
)
from pypdf import PdfReader
from webtools.models import DesignerColorCatalog

from .designer_helpers import designer_session_cookie
from .test_designer_import import in_database

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def make_shed(load, serial, style, width, length, deck="lower", options=(), **extra):
    shed = Shed.objects.create(
        serial=serial,
        style=style,
        width=width,
        length=length,
        load=load,
        planner_assigned_deck=deck,
        status=Shed.Status.ORDERED,
        siding_painted=True,
        siding_color=extra.pop("siding_color", "LGray"),
        trim_color="Black",
        roofing_color="CGray",
        **extra,
    )
    for code, name, wall, offset in options:
        option, _ = ShedOption.objects.get_or_create(code=code, defaults={"name": name})
        assignment = ShedOptionAssignment.objects.create(
            shed=shed, option=option, quantity=1
        )
        if wall:
            FloorplanPlacement.objects.create(
                shed=shed,
                option_assignment=assignment,
                placement_index=1,
                **to_legacy(wall, offset, int(width), int(length)),
            )
    return shed


def make_load():
    shades = {
        "paint:LGray": "#b9bcb8",
        "paint:Blue": "#2c3e55",
        "paint:Black": "#26282b",
        "roof:CGray": "#4b4d50",
    }
    DesignerColorCatalog.objects.update_or_create(
        pk=1, defaults={"colors": [{"id": k, "hex": v} for k, v in shades.items()]}
    )
    load = TruckLoad.objects.create(load_number=77, year=2026)
    door = ("SPODD5", "5' Double Door")
    make_shed(
        load,
        "TOP-1",
        "AFram",
        "8",
        "10",
        "top",
        door_location="gable",
        options=[(*door, None, 0)],
    )
    make_shed(
        load,
        "DORMER-2",
        "Class",
        "10",
        "14",
        NED=True,
        door_location="side",
        siding_color="Blue",
        options=[
            ("SOTD", "Transom Dormer", None, 0),
            (*door, "front", 0),
            ("SOCM", "Medium Cupola", None, 0),
        ],
    )
    make_shed(load, "BARN-3", "DBarn", "10", "12", options=[(*door, "right", 0)])
    kit = make_shed(
        load, "KIT-4", "AFram", "8", "8", options=[("SOBOS", "Build On Site", None, 0)]
    )
    kit.kit_width, kit.kit_length = "8", "6"
    kit.save()
    return load


@pytest.fixture
def review(page, live_server):
    load = in_database(make_load)
    cookie = designer_session_cookie("load-reviewer", staff=True)
    page.context.add_cookies(
        [{"name": "sessionid", "value": cookie, "url": live_server.url}]
    )
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{live_server.url}/delivery/loads/{load.pk}/review/")
    yield page
    assert errors == []


STOP_DRAWING = """(() => {
  const real = window.fetch;
  window.fetch = (url, ...rest) => String(url).includes('/shed-models/')
    ? Promise.reject(new TypeError('Stopped by the test')) : real(url, ...rest);
})()"""


def stop_drawing(page):
    """Make the shed data request fail, on this page and any opened after it.

    Done inside the page because Playwright's request blocking sometimes let the
    real request through when it was turned on after the page had opened.
    """
    page.evaluate(STOP_DRAWING)
    page.add_init_script(STOP_DRAWING)


def open_real(page):
    page.get_by_role("button", name="Real shapes").click()
    page.locator("#load-real-comparison table").wait_for()


def row(page, serial):
    return page.locator("#load-real-comparison tbody tr").filter(has_text=serial)


def test_real_shapes_are_the_default_and_the_choice_is_remembered(review):
    page = review
    schematic = page.locator("#load-visualization")
    real = page.locator("#load-real-view")
    page.locator("#load-real-comparison table").wait_for()
    assert real.locator("canvas").is_visible() and not schematic.is_visible()
    page.get_by_role("button", name="Schematic").click()
    assert schematic.is_visible() and not real.is_visible()
    assert not page.locator("#load-view-front").is_visible()
    page.reload()
    page.wait_for_function("document.querySelector('[data-load-view]').dataset.ready")
    assert schematic.is_visible() and not real.is_visible()


def test_comparison_explains_direction_and_keeps_the_planned_numbers(review):
    page = review
    highest = page.locator("#load-visualization-data").text_content()
    open_real(page)
    assert "Dormer to the right." in row(page, "DORMER-2").inner_text()
    assert "Gable door to the rear." in row(page, "BARN-3").inner_text()
    top = row(page, "TOP-1").inner_text()
    assert "Gable door to the rear." in top
    assert "1 door or window position not saved" in top
    assert "A kit travels in pieces" in row(page, "KIT-4").inner_text()
    assert page.locator("#load-visualization-data").text_content() == highest


def test_selection_is_shared_with_the_details_below(review):
    page = review
    open_real(page)
    page.locator("button.load-tag", has_text="BARN-3").dispatch_event("click")
    assert "BARN-3" in page.locator("#load-visualization-detail").inner_text()
    assert "selected" in page.locator(
        "button.load-tag", has_text="BARN-3"
    ).get_attribute("class")
    page.locator("[data-select-shed]", has_text="DORMER-2").click()
    assert "selected" in page.locator(
        "button.load-tag", has_text="DORMER-2"
    ).get_attribute("class")
    assert "selected" not in page.locator(
        "button.load-tag", has_text="BARN-3"
    ).get_attribute("class")
    for name in (
        "left",
        "right",
        "top",
        "bottom",
        "side",
        "front",
        "passenger",
        "in",
        "out",
        "reset",
    ):
        page.locator(f"#load-view-{name}").click()


def test_a_failure_falls_back_to_the_schematic(review):
    page = review
    stop_drawing(page)
    page.reload()
    page.get_by_text("could not be shown").wait_for()
    assert page.locator("#load-visualization").is_visible()


PLACED = """async (facts) => {
  const { LoadScene } = await import('/static/delivery/load_scene.js');
  const THREE = await import('/static/shed_designer/vendor/three.module.min.js');
  const scene = new LoadScene(), data = JSON.parse(document.getElementById('load-visualization-data').textContent);
  const url = document.getElementById('load-real-view').dataset.url;
  scene.setModels(await (await fetch(url)).json());
  const view = document.createElement('div'), table = document.createElement('div');
  view.style.cssText = 'width:600px;height:400px';
  document.body.append(view, table);
  scene.attach(view, table, data);
  const result = {};
  for (const deck of data.decks) for (const box of deck.boxes) {
    const { group } = scene.items.get(`${box.kind}-${box.id}`);
    const size = new THREE.Box3().setFromObject(group), walls = {};
    const names = [];
    group.traverse(o => {
      if (o.name.startsWith('dormer-')) names.push([o.name, new THREE.Box3().setFromObject(o).getCenter(new THREE.Vector3()).z]);
      // An opening's parts carry its wall. A bare wall is the group's direct child.
      if (o.userData.wall && o.isMesh && o.parent !== group.children[0]) (walls[o.userData.wall] ??= new THREE.Box3()).expandByObject(o);
    });
    result[box.label] = { from: size.min.x, to: size.max.x, bottom: size.min.y, middle: (size.min.x + size.max.x) / 2,
      planned: [(deck.name === 'top' ? 0 : data.decks[0].length) + box.x, box.length, deck.height_inches / 12], names,
      doors: Object.fromEntries(Object.entries(walls).map(([w, b]) => { const c = b.getCenter(new THREE.Vector3()); return [w, [c.x, c.z]]; })) };
  }
  return result;
}"""


def test_sheds_sit_where_planned_and_face_the_right_way(review):
    sheds = review.evaluate(PLACED)
    for label, shed in sheds.items():
        start, length, deck = shed["planned"]
        assert shed["bottom"] == pytest.approx(deck, abs=0.02), label
        assert shed["middle"] == pytest.approx(start + length / 2, abs=0.05), label
        # Eaves and trim reach about 7 in past each end.
        assert start - 0.8 < shed["from"] <= start + 0.01, label
    # z is negative on the passenger side.
    dormer = sheds["DORMER-2"]
    assert dormer["names"][0][0] == "dormer-transom" and dormer["names"][0][1] < -1
    assert dormer["doors"]["front"][1] < -4
    # Gable doors face the rear, wherever they were saved.
    for label, wall in (("BARN-3", "right"), ("TOP-1", "left")):
        assert sheds[label]["doors"][wall][0] > sheds[label]["middle"] + 4, label


REFRESH = """async () => {
  const text = await (await fetch(location.pathname + '?panel=visualization')).text();
  const next = new DOMParser().parseFromString(text, 'text/html').getElementById('load-plan');
  document.getElementById('load-plan').replaceWith(next);
  initLoadVisualization();
}"""


def test_the_real_view_survives_a_plan_refresh(review):
    """Moving a shed replaces the drawing, as load_edits.js does."""
    page = review
    open_real(page)
    page.locator("button.load-tag", has_text="BARN-3").dispatch_event("click")
    page.evaluate(REFRESH)
    page.locator("#load-real-comparison table").wait_for()
    assert page.locator("#load-real-view canvas").is_visible()
    assert page.locator("button.load-tag.selected", has_text="BARN-3").count() == 1


def test_the_loading_guide_uses_the_real_sheds(review):
    page = review
    with page.expect_request(
        lambda r: "loading-guide.pdf" in r.url and r.method == "POST"
    ) as opened:
        page.get_by_role("link", name="Loading Guide PDF").click()
    sent = opened.value
    fields = {name: value[0] for name, value in parse_qs(sent.post_data).items()}
    response = page.context.request.post(
        sent.url, form=fields, headers={"Referer": sent.url}
    )
    assert response.headers["content-type"] == "application/pdf"
    pages = PdfReader(BytesIO(response.body())).pages
    assert [len(pdf_page.images) for pdf_page in pages] == [1, 2]
    text = pages[0].extract_text()
    assert "Dormer passenger" in text and "Gable door rear" in text
    # A plan that changed in the meantime is not printed with the old picture.
    fields["key"] = "0" * 64
    response = page.context.request.post(
        sent.url, form=fields, headers={"Referer": sent.url}
    )
    assert "The load changed while its guide was drawn" in response.text()


def test_the_loading_guide_still_opens_when_drawing_fails(review):
    page = review
    stop_drawing(page)
    with page.expect_request(re.compile(r"loading-guide.pdf\?schematic=1")) as opened:
        page.get_by_role("link", name="Loading Guide PDF").click()
    assert opened.value.method == "GET"


def test_scripts_are_not_served_from_an_old_cache(review):
    """An outdated drawing script once left the Loading Guide on the schematic."""
    page = review
    text = page.evaluate(
        """async () => {
      await navigator.serviceWorker.ready;
      if (!navigator.serviceWorker.controller) {
        await new Promise(r => navigator.serviceWorker.addEventListener('controllerchange', r, { once: true }));
      }
      const url = '/static/delivery/load_scene.js';
      for (const name of await caches.keys()) await (await caches.open(name)).put(url, new Response('old copy'));
      return (await fetch(url)).text();
    }"""
    )
    assert "class LoadScene" in text


@pytest.mark.parametrize("fails", [False, True])
def test_the_email_preview_draws_the_sheds_and_sends_nothing(review, fails):
    page = review
    in_database(lambda: TruckLoad.objects.update(ordered=True))
    if fails:
        stop_drawing(page)
    page.goto(page.url.replace("/review/", "/ordered-email/"))
    if fails:
        page.get_by_text("this email uses the schematic").wait_for()
        kind = "png"
    else:
        page.locator("input[name=picture_signature][value]:not([value=''])").wait_for(
            state="attached"
        )
        kind = "jpeg"
    picture = page.frame_locator("iframe[title='Email preview']").locator("img")
    assert picture.get_attribute("src").startswith(f"data:image/{kind};base64,")
    if not fails:
        page.locator("iframe").screenshot(path="/tmp/snap/email.png")
    assert in_database(NotificationDelivery.objects.count) == 0


VIEW = """async (name) => {
  const { LoadScene } = await import('/static/delivery/load_scene.js');
  const THREE = await import('/static/shed_designer/vendor/three.module.min.js');
  const scene = new LoadScene(), url = document.getElementById('load-real-view').dataset.url;
  const drawing = await (await fetch(url)).json();
  scene.setModels(drawing);
  const view = document.createElement('div');
  view.style.cssText = 'width:900px;height:450px;position:relative';
  document.body.append(view);
  scene.attach(view, document.createElement('div'), drawing.plan);
  const read = () => ({ floorplan: scene.floorplan,
    direction: scene.camera.position.clone().sub(scene.controls.target).normalize().toArray(),
    sheds: Object.fromEntries([...scene.items.values()].filter(i => i.model).map(i => [i.tag.querySelector('strong').textContent, {
      model: !!i.model.parent, plan: !!i.plan.parent, texts: (() => { const t = [];
        i.plan.traverse(o => { if (o.name === 'door-width') { const up = new THREE.Vector3(0, 1, 0).transformDirection(o.matrixWorld);
          t.push([o.userData.text, up.z, o.getWorldPosition(new THREE.Vector3()).z]); } }); return t; })() }])) });
  scene.look(name); scene.draw();
  const looked = read();
  scene.look('left'); scene.draw();
  const result = { looked, turned: read() };
  scene.dispose(); view.remove();
  return result;
}"""


def test_top_view_shows_the_designer_floorplans(review):
    result = review.evaluate(VIEW, "top")
    assert result["looked"]["floorplan"] and result["looked"]["direction"][1] > 0.99
    for label, shed in result["looked"]["sheds"].items():
        assert (shed["model"], shed["plan"]) == (False, True), label
        for text, up, _ in shed["texts"]:
            assert up == pytest.approx(-1, abs=0.01), (label, text)  # reads upright
    # The side door is on the passenger side, at the top of the drawing.
    ((text, _, z),) = result["looked"]["sheds"]["DORMER-2"]["texts"]
    assert text == "5'" and z < -5
    # Turning the drawing brings the real sheds back.
    assert not result["turned"]["floorplan"]
    for shed in result["turned"]["sheds"].values():
        assert (shed["model"], shed["plan"]) == (True, False)


def test_front_view_looks_from_the_hitch(review):
    page = review
    result = page.evaluate(VIEW, "front")
    assert result["looked"]["direction"][0] < -0.99
    assert all(shed["model"] for shed in result["looked"]["sheds"].values())
    open_real(page)
    page.locator("#load-view-front").click()
    page.wait_for_timeout(300)
    boxes = page.locator("button.load-tag").evaluate_all(
        "tags => tags.map(t => { const r = t.getBoundingClientRect(); return [r.top, r.bottom]; })"
    )
    frame = page.locator("#load-real-view").bounding_box()
    assert min(top for top, _ in boxes) >= frame["y"] - 1
    ordered = sorted(boxes)
    for (_, bottom), (top, _) in zip(ordered, ordered[1:]):
        assert top >= bottom - 1  # stacked, not overlapping
