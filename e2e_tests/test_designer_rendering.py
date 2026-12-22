"""The 3D viewer draws only when something changed, and reuses what is on the GPU."""

import pytest
from playwright.sync_api import expect

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

COUNT_WEBGL_CALLS = """
(() => {
  const count = window.webgl = { draws: 0, shaders: 0, uploads: 0, lastDraw: 0 };
  const gl = WebGL2RenderingContext.prototype;
  const watch = (name, seen) => {
    const original = gl[name];
    gl[name] = function (...args) { seen(args); return original.apply(this, args); };
  };
  for (const name of ['drawArrays', 'drawElements']) {
    watch(name, () => { count.draws++; count.lastDraw = performance.now(); });
  }
  watch('linkProgram', () => { count.shaders++; });
  for (const name of ['texImage2D', 'texSubImage2D']) {
    watch(name, (args) => {
      if (args.some((arg) => arg instanceof HTMLCanvasElement)) count.uploads++;
    });
  }
})();
"""


def settle(page):
    """Wait until the viewer has stopped drawing. An endless render loop times out."""
    page.wait_for_function(
        "webgl.draws > 0 && performance.now() - webgl.lastDraw > 400", timeout=15000
    )


def reset_counts(page):
    page.evaluate("Object.assign(webgl, { draws: 0, shaders: 0, uploads: 0 })")


def counts(page):
    return page.evaluate("({ ...webgl })")


@pytest.fixture
def designer(page, live_server):
    page.add_init_script(COUNT_WEBGL_CALLS)
    page.goto(live_server.url + "/designer/")
    page.get_by_role("button", name="Start Designing").click()
    expect(page.locator("#stage canvas")).to_be_visible()
    settle(page)
    reset_counts(page)
    return page


def test_viewer_is_idle_until_something_changes(designer):
    page = designer
    page.wait_for_timeout(500)
    assert counts(page)["draws"] == 0

    def redraws(action):
        reset_counts(page)
        action()
        page.wait_for_function("webgl.draws > 0")
        settle(page)

    redraws(lambda: page.get_by_label("Rotate left").click())
    redraws(lambda: page.get_by_label("Zoom in").click())
    redraws(lambda: page.set_viewport_size({"width": 1000, "height": 700}))
    redraws(lambda: page.get_by_role("tab", name="Top View", exact=True).click())
    redraws(lambda: page.get_by_label("Show door swings", exact=True).check())
    redraws(lambda: page.get_by_role("tab", name="3D", exact=True).click())

    # The labels are placed when a frame is drawn, so turning them on has to draw one.
    redraws(lambda: page.get_by_label("Show dimensions").click())
    expect(page.locator("#dims .dim-label")).to_have_count(2)

    box = page.locator("#stage canvas").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def drag():
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 80, y, steps=4)
        page.mouse.up()

    redraws(drag)

    # Spin keeps drawing until it is turned off again.
    spin = page.get_by_label("Spin", exact=True)
    spin.click()
    for _ in range(2):
        reset_counts(page)
        page.wait_for_function("webgl.draws > 0")
    redraws(spin.click)


def test_panel_changes_reuse_shaders_and_textures(designer):
    page = designer
    # Opening a section, or an option the model doesn't show, leaves the picture alone.
    page.get_by_role("button", name="Interior", exact=True).click()
    page.locator("[data-interior]").first.click()
    page.wait_for_timeout(500)
    assert counts(page)["draws"] == 0

    page.get_by_role("button", name="Colors", exact=True).click()
    before = page.locator("#stage canvas").evaluate("el => el.toDataURL()")
    page.locator("[data-custom-color=siding]").evaluate(
        """el => {
            el.value = '#aa3322';
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }"""
    )
    page.wait_for_function("webgl.draws > 0")
    settle(page)
    after = counts(page)
    assert (after["shaders"], after["uploads"]) == (0, 0)
    assert page.locator("#stage canvas").evaluate("el => el.toDataURL()") != before


def test_viewer_redraws_after_losing_the_webgl_context(designer):
    page = designer
    canvas = page.locator("#stage canvas")
    before = canvas.evaluate("el => el.toDataURL()")
    canvas.evaluate(
        """el => {
            const lost = el.getContext('webgl2').getExtension('WEBGL_lose_context');
            el.addEventListener('webglcontextlost', () => setTimeout(() => lost.restoreContext()));
            lost.loseContext();
        }"""
    )
    page.wait_for_function("webgl.draws > 0")
    settle(page)
    assert canvas.evaluate("el => el.toDataURL()") == before


def test_viewer_modules_are_preloaded_once(page, live_server):
    requested = []
    page.on("request", lambda request: requested.append(request.url.split("?")[0]))
    page.goto(live_server.url + "/designer/")
    expect(page.locator("#stage canvas")).to_be_attached()
    preloads = page.locator("link[rel=modulepreload]").evaluate_all(
        "links => links.map(link => link.href)"
    )
    assert any(url.endswith("/vendor/three.module.min.js") for url in preloads)
    # A preload URL that differs from the imported one would download the file twice.
    loaded = [url for url in requested if url.endswith(".js")]
    assert all(loaded.count(url) == 1 for url in preloads)
    names = [url.rsplit("/", 1)[1] for url in loaded]
    assert len(names) == len(set(names))
