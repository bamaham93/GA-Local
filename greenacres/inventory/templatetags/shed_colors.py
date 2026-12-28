from django import template
from inventory.shed_colors import color_swatch, saved_shades

register = template.Library()


@register.inclusion_tag("inventory/partials/shed_color_cell.html", takes_context=True)
def shed_color_cell(context, shed, part):
    """A table cell naming a shed's color on a background of that color."""
    # Keep the palette on the request so a page reads it once, not once per cell.
    request = context.get("request")
    store = context.render_context if request is None else request.__dict__
    if "_shed_shades" not in store:
        store["_shed_shades"] = saved_shades()
    return {
        "label": part.title(),
        "swatch": color_swatch(shed, part, store["_shed_shades"]),
    }
