import os
from unittest.mock import patch

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory

from greenacres.context_processors import environment_banner


def render_base():
    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    return render_to_string("base.html", request=request)


@patch.dict(os.environ, {"CROSSCUT_ENVIRONMENT": "production"})
def test_production_environment_is_production():
    assert environment_banner(None)["crosscut_is_production"] is True


@patch.dict(os.environ, {"CROSSCUT_ENVIRONMENT": "development"})
def test_development_environment_is_not_production():
    assert environment_banner(None)["crosscut_is_production"] is False


@patch.dict(os.environ, {"CROSSCUT_ENVIRONMENT": "development"})
def test_base_template_tints_non_production_body():
    assert 'cc-environment-development cc-nonprod' in render_base()


@patch.dict(os.environ, {"CROSSCUT_ENVIRONMENT": "production"})
def test_base_template_leaves_production_body_untinted():
    assert "cc-nonprod" not in render_base()


@patch.dict(os.environ, {"CROSSCUT_ENVIRONMENT": "staging"})
def test_explicit_environment_controls_template_identity():
    context = environment_banner(None)
    assert context["crosscut_environment"] == "staging"
    assert context["crosscut_environment_label"] == "Staging"
    assert context["crosscut_is_production"] is False
    assert 'cc-environment-staging' in render_base()
