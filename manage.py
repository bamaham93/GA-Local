#!/usr/bin/env python
import os
from pathlib import Path
import runpy
import sys


def main():
    inner_root = Path(__file__).resolve().parent / "greenacres"
    inner_manage = inner_root / "manage.py"
    os.chdir(inner_root)
    sys.path.insert(0, str(inner_root))
    sys.argv[0] = str(inner_manage)
    runpy.run_path(str(inner_manage), run_name="__main__")


if __name__ == "__main__":
    main()
