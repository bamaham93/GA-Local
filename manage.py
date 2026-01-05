#!/usr/bin/env python
"""Lightweight root manage.py that forwards to the package's manage module.

This allows commands like `python manage.py test` to work from the repository root
and mirrors common deployment layouts without duplicating logic.
"""
from greenacres import manage as _manage


if __name__ == "__main__":
    _manage.main()
