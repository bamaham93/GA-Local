# file: webtools/tests/test_template_render.py
from django.template import loader, Context


def test_web_and_inventory_template_shows_resolved_and_photo_serial():
    tpl = loader.get_template("webtools/web_and_inventory.html")
    ctx = {
        "inventory_and_web": [
            {
                "serial": "W123",
                "resolved_serial": "LS123",
                "photo_serial": "W123",
                "img_link": None,
                "description": "Test shed",
                "status": "IN STOCK!",
            }
        ]
    }
    html = tpl.render(Context(ctx))
    assert "LS123" in html  # heading uses resolved (inventory) serial
    assert "(photo W123)" in html  # shows the photo/web serial hint
