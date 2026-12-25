from django import template

register = template.Library()


@register.filter
def person(user):
    """A staff member's name, or a stand-in once the account is deleted."""
    if not user:
        return "Former user"
    return user.get_full_name() or user.username
