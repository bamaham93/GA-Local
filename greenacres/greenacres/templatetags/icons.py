from django import template

register = template.Library()

@register.inclusion_tag("components/icon.html")
def cc_icon(name, tone="brand", label=None, size=""):
    """Render a CrossCut SVG icon from the shared sprite.

    name: symbol suffix, e.g. "shed-calculator"
    tone: brand, workflow, secondary, system, info, warning, error, muted
    label: optional accessible label. Omit when adjacent visible text labels the icon.
    size: optional sm, lg, xl
    """
    return {
        "name": name,
        "tone": tone,
        "label": label,
        "size": size,
    }
