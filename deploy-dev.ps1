param(
    [string]$AppDir = $env:CROSSCUT_DEV_APP_DIR,
    [string]$TargetSha = $env:GITHUB_SHA,
    [string]$Branch = "dev",
    [string]$ServiceName = "CrossCutDev",
    [string]$HealthUrl = $env:CROSSCUT_DEV_HEALTH_URL
)

$ErrorActionPreference = "Stop"

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [Parameter(ValueFromRemainingArguments = $true)]
        [string[]]$Arguments
    )

    & $FilePath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $FilePath $($Arguments -join ' ')"
    }
}

if ([string]::IsNullOrWhiteSpace($AppDir)) {
    $AppDir = Join-Path $env:USERPROFILE "Documents\GA-Local-dev"
}

if ([string]::IsNullOrWhiteSpace($HealthUrl)) {
    $HealthUrl = "http://127.0.0.1:8000/api/health/"
}

$ProjectDir = Join-Path $AppDir "greenacres"
$VenvPython = Join-Path $AppDir ".venv\Scripts\python.exe"
$LegacyVenvPython = Join-Path $AppDir "venv\Scripts\python.exe"

Write-Host "=== Dev deploy start: $(Get-Date -Format o) ==="
Write-Host "AppDir: $AppDir"
Write-Host "Branch: $Branch"
Write-Host "TargetSha: $TargetSha"
Write-Host "ServiceName: $ServiceName"
Write-Host "HealthUrl: $HealthUrl"

if (-not (Test-Path (Join-Path $AppDir ".git"))) {
    throw "Expected an existing Git checkout at $AppDir"
}

Invoke-NativeCommand git -c "safe.directory=$AppDir" -C $AppDir fetch origin $Branch

if ([string]::IsNullOrWhiteSpace($TargetSha)) {
    $TargetSha = "origin/$Branch"
}

Invoke-NativeCommand git -c "safe.directory=$AppDir" -C $AppDir checkout $Branch
Invoke-NativeCommand git -c "safe.directory=$AppDir" -C $AppDir reset --hard $TargetSha

if (Test-Path $VenvPython) {
    $Python = $VenvPython
} elseif (Test-Path $LegacyVenvPython) {
    $Python = $LegacyVenvPython
} else {
    $PythonLauncher = Get-Command python -ErrorAction Stop
    Invoke-NativeCommand $PythonLauncher.Source -m venv (Join-Path $AppDir ".venv")
    $Python = $VenvPython
}

Write-Host "Python: $Python"

Invoke-NativeCommand $Python -m pip install --upgrade pip
Invoke-NativeCommand $Python -m pip install -r (Join-Path $AppDir "requirements.txt")

Push-Location $ProjectDir
try {
    Invoke-NativeCommand $Python manage.py migrate --noinput
    Invoke-NativeCommand $Python manage.py collectstatic --noinput
    Invoke-NativeCommand $Python manage.py check
} finally {
    Pop-Location
}

$Service = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if (-not $Service) {
    throw "No Windows service named $ServiceName found; dev deployment cannot verify that CrossCut was restarted."
}

Write-Host "Restarting Windows service $ServiceName"
Restart-Service -Name $ServiceName -Force

$Service = Get-Service -Name $ServiceName -ErrorAction Stop
$Service.WaitForStatus("Running", [TimeSpan]::FromSeconds(30))

Write-Host "Checking health endpoint $HealthUrl"
$Response = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 15
if ($Response.StatusCode -lt 200 -or $Response.StatusCode -ge 400) {
    throw "Health check failed with HTTP $($Response.StatusCode): $HealthUrl"
}

Write-Host "=== Dev deploy complete: $(Get-Date -Format o) ==="
