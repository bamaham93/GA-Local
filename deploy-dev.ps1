param(
    [string]$AppDir = $env:CROSSCUT_DEV_APP_DIR,
    [string]$TargetSha = $env:GITHUB_SHA,
    [string]$Branch = "dev"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($AppDir)) {
    $AppDir = Join-Path $env:USERPROFILE "Documents\GA-Local-dev"
}

$ProjectDir = Join-Path $AppDir "greenacres"
$VenvPython = Join-Path $AppDir ".venv\Scripts\python.exe"
$LegacyVenvPython = Join-Path $AppDir "venv\Scripts\python.exe"

Write-Host "=== Dev deploy start: $(Get-Date -Format o) ==="
Write-Host "AppDir: $AppDir"
Write-Host "Branch: $Branch"
Write-Host "TargetSha: $TargetSha"

if (-not (Test-Path (Join-Path $AppDir ".git"))) {
    throw "Expected an existing Git checkout at $AppDir"
}

git -c "safe.directory=$AppDir" -C $AppDir fetch origin $Branch

if ([string]::IsNullOrWhiteSpace($TargetSha)) {
    $TargetSha = "origin/$Branch"
}

git -c "safe.directory=$AppDir" -C $AppDir checkout $Branch
git -c "safe.directory=$AppDir" -C $AppDir reset --hard $TargetSha

if (Test-Path $VenvPython) {
    $Python = $VenvPython
} elseif (Test-Path $LegacyVenvPython) {
    $Python = $LegacyVenvPython
} else {
    $PythonLauncher = Get-Command python -ErrorAction Stop
    & $PythonLauncher.Source -m venv (Join-Path $AppDir ".venv")
    $Python = $VenvPython
}

Write-Host "Python: $Python"

& $Python -m pip install --upgrade pip
& $Python -m pip install -r (Join-Path $AppDir "requirements.txt")

Push-Location $ProjectDir
try {
    & $Python manage.py migrate --noinput
    & $Python manage.py collectstatic --noinput
    & $Python manage.py check
} finally {
    Pop-Location
}

$Service = Get-Service -Name "CrossCutDev" -ErrorAction SilentlyContinue
if ($Service) {
    Write-Host "Restarting Windows service CrossCutDev"
    Restart-Service -Name "CrossCutDev" -Force
} else {
    Write-Host "No Windows service named CrossCutDev found; start or restart the dev server manually if it is running interactively."
}

Write-Host "=== Dev deploy complete: $(Get-Date -Format o) ==="
