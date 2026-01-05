# Quick pinning script for Windows (uses .venv if present or creates it)
# Usage: powershell -ExecutionPolicy Bypass -File .\greenacres\pin-requirements-quick.ps1

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $repoRoot

$venvPath = Join-Path $repoRoot '.venv'
$pythonExe = Join-Path $venvPath 'Scripts\python.exe'

if (-not (Test-Path $pythonExe)) {
    Write-Output "Creating virtualenv at $venvPath"
    python -m venv .venv
}

if (-not (Test-Path $pythonExe)) {
    Write-Error "Unable to find python.exe in .venv; ensure Python is installed and on PATH. Aborting."
    exit 1
}

$timestamp = (Get-Date).ToString('yyyyMMdd-HHmmss')
$backup = "requirements.txt.bak.$timestamp"
Copy-Item -Path requirements.txt -Destination $backup -ErrorAction SilentlyContinue
Write-Output "Backed up requirements.txt to $backup"

Write-Output "Installing packages from requirements.txt into .venv"
& $pythonExe -m pip install --upgrade pip setuptools wheel
& $pythonExe -m pip install -r requirements.txt

Write-Output "Freezing exact installed versions to requirements.txt"
& $pythonExe -m pip freeze | Out-File -Encoding ASCII -FilePath requirements.txt -Force

Write-Output "Done. requirements.txt is now pinned. Backup: $backup"
Write-Output "If you prefer a reproducible workflow, consider using pip-tools (pip-compile)."
