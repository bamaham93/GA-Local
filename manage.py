#!/usr/bin/env python
"""Root `manage.py` that loads the project's inner `manage.py` directly.

This avoids ambiguity when there are nested packages named `greenacres`.
It loads `greenacres/manage.py` via importlib and calls its `main()`.
"""
import sys
from pathlib import Path
import importlib.util


def _ensure_inner_package_on_path():
    repo_root = Path(__file__).resolve().parent
    inner_pkg = str(repo_root / "greenacres")
    if inner_pkg not in sys.path:
        sys.path.insert(0, inner_pkg)


def main():
    repo_root = Path(__file__).resolve().parent
    inner_manage = repo_root / "greenacres" / "manage.py"

    if inner_manage.exists():
        # Ensure the inner project package dir is on sys.path so
        # `import greenacres.settings` inside the loaded manage.py resolves
        # to the correct package (repo_root/greenacres).
        inner_pkg_dir = str(repo_root / "greenacres")
        if inner_pkg_dir not in sys.path:
            sys.path.insert(0, inner_pkg_dir)

        spec = importlib.util.spec_from_file_location(
            "greenacres_manage_module", str(inner_manage)
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        loader = spec.loader
        if loader is None:
            raise RuntimeError("Can't load inner manage.py")
        loader.exec_module(module)
        if hasattr(module, "main"):
            module.main()
            return
        # fallback to ensure package path and import as module

    # Fallback: ensure inner package on path and import via package
    _ensure_inner_package_on_path()
    from greenacres import manage as _manage

    _manage.main()


if __name__ == "__main__":
    main()
#!/usr/bin/env python
"""Lightweight root manage.py that forwards to the package's manage module.

This ensures running `python manage.py ...` from the repo root resolves the
actual Django project package (the inner `greenacres/` directory) even when the
repository contains a same-named outer directory.
"""
import sys
from pathlib import Path


# Put the inner project package directory (repo-root/greenacres) first on sys.path
_REPO_ROOT = Path(__file__).resolve().parent
_INNER_PKG_DIR = str(_REPO_ROOT / "greenacres")
if _INNER_PKG_DIR not in sys.path:
    sys.path.insert(0, _INNER_PKG_DIR)

from greenacres import manage as _manage


if __name__ == "__main__":
    _manage.main()
