from delivery.models import LoadingBriefSettings
from delivery.services.loading_brief import due_briefs
from delivery.views import can_manage_load
from django import template

register = template.Library()


@register.inclusion_tag("delivery/_due_briefs.html", takes_context=True)
def due_loading_briefs(context):
    """Reminders above the load screens, for people who can send them."""
    request = context.get("request")
    user = getattr(request, "user", None)
    if user is None or not can_manage_load(user):
        return {"due": []}
    return {
        "due": due_briefs(),
        "automatic": LoadingBriefSettings.current().mode
        == LoadingBriefSettings.Mode.AUTO,
    }
