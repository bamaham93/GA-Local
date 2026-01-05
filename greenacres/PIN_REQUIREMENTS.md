Pinning requirements — recommended commands

Quick (fast, pins exactly from a local virtualenv):

1. Create a venv and install current requirements

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1   # or use the python in .venv directly
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
```

2. Freeze installed versions (overwrites requirements.txt; backup created)

```powershell
python -m pip freeze > requirements.txt
```

Or, using the included helper script on Windows (from repo root):

```powershell
powershell -ExecutionPolicy Bypass -File .\greenacres\pin-requirements-quick.ps1
```

Recommended (more reproducible): use pip-tools

1. Install pip-tools in your venv:

```powershell
python -m pip install pip-tools
```

2. Create a top-level requirements.in listing only top-level packages (one per line).
3. Run:

```powershell
python -m piptools.compile --output-file=requirements.txt requirements.in
```

This approach keeps top-level dependencies editable while producing a fully pinned requirements.txt.

Notes:
- The quick method will include all environment packages (dev tools). Consider building a clean venv first.
- Always back up requirements.txt before overwriting.
- After pinning, update CI to use the pinned file and add a job that checks for drift periodically.
