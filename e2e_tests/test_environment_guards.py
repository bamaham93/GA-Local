"""Tests that validate dependency-guard behavior for pytest collection."""
import importlib.util


def test_importlib_runtime_probe_is_callable():
    """Sanity check that the environment probe works in constrained runners."""
    assert importlib.util.find_spec("sys") is not None
