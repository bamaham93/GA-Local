import base64
import json
from urllib.parse import quote

import pytest


@pytest.mark.e2e
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("dimension", ["width", "length"])
@pytest.mark.parametrize(
    "value",
    ['<img src=x onerror="window.dimensionXss=true">', "12", None, {}, [], 0, -1, 1e300],
)
def test_shared_dimensions_are_safe(page, live_server, dimension, value):
    page.add_init_script("window.dimensionXss = false;")
    encoded = base64.b64encode(json.dumps({dimension: value}).encode()).decode()
    page.goto(live_server.url + "/designer/#d=" + quote(encoded))
    title = page.locator("#title")
    title.wait_for()
    page.wait_for_function("location.hash.startsWith(\'#d=\') && typeof JSON.parse(atob(location.hash.slice(3))).width === \'number\' && typeof JSON.parse(atob(location.hash.slice(3))).length === \'number\'")
    assert title.locator("img").count() == 0
    assert page.evaluate("window.dimensionXss") is False
    assert "<img" not in title.inner_text()
    assert page.evaluate(
        """() => {
          const state = JSON.parse(atob(location.hash.slice(3)));
          return [state.width, state.length].every(
            n => typeof n === 'number' && Number.isFinite(n) && n > 0 && n < 1000
          );
        }"""
    )
