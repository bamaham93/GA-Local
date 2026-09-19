from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, override_settings

from greenacres.context_processors import environment_banner


def render_base():
    """Render base.html through the real engine so context processors run."""
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    return render_to_string("base.html", request=request)


@override_settings(DEBUG=False)
def test_debug_off_is_production():
    assert environment_banner(None)["crosscut_is_production"] is True


@override_settings(DEBUG=True)
def test_debug_on_is_not_production():
    assert environment_banner(None)["crosscut_is_production"] is False


@override_settings(DEBUG=True)
def test_base_template_tints_non_production_body():
    assert 'class="cc-nonprod"' in render_base()


@override_settings(DEBUG=False)
def test_base_template_leaves_production_body_untinted():
    assert "cc-nonprod" not in render_base()
