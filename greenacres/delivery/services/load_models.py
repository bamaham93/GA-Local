"""What Load Review needs to draw each shed as the 3D Designer would (issue #684).

This sends facts, not shapes: the shed's options, saved positions, colors and which way
it faces on the truck. The browser works out the shape with the Designer's own code.
"""

from greenacres.designer_colors import palette_payload
from inventory.designer_import import apply_saved_design, shed_preview
from inventory.models import Shed
from inventory.shed_geometry import geometry_for_shed

# Free text can hold customer details, and drawing needs none of it.
PRIVATE_OPTION_FIELDS = ("note", "color", "window_grid_color")


def shed_model(shed):
    if shed.is_kit:
        return {"reason": "A kit travels in pieces, so it is drawn as a box"}
    try:
        payload = shed_preview(shed)
    except (TypeError, ValueError):
        return {"reason": "This shed's size cannot be read"}
    if not payload["configuration"]["style"]:
        return {"reason": "The Designer has no matching style"}
    apply_saved_design(payload, getattr(shed, "designer_creation", None))
    if saved := payload.pop("fallback_configuration", None):
        payload["fallback_configuration"] = {"walls": saved.get("walls") or {}}
    payload["configuration"].pop("notes", None)
    payload.pop("exceptions", None)
    for option in payload["options"]:
        for name in PRIVATE_OPTION_FIELDS:
            option.pop(name, None)
    geometry = geometry_for_shed(shed)
    return {
        "design": payload,
        "loading": geometry.loading,
        # Walls taken from the shed's door location, for doors with no saved position.
        "door_walls": {
            f"{item['assignment_id']}:{item['index']}": item["wall"]
            for item in geometry.unplaced
            if item["wall"]
        },
    }


def load_models(load):
    sheds = Shed.objects.filter(load=load, contained_in_shed__isnull=True)
    return {
        "colors": palette_payload(),
        "sheds": {
            str(shed.pk): shed_model(shed)
            for shed in sheds.select_related("designer_creation").order_by("pk")
        },
    }
