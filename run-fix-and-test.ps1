<#
Run formatting, linting, pre-commit hooks and tests using the project's .venv python.
Usage (from repo root):
  PowerShell: .\run-fix-and-test.ps1 [-Commit]

If -Commit is passed, formatting changes will be automatically committed.
#>
param(
    [switch]$Commit
)

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $repoRoot

$venvPath = Join-Path $repoRoot '.venv'
$pyCandidate = Join-Path $venvPath 'Scripts\python.exe'
if (Test-Path $pyCandidate) { $py = $pyCandidate } else { $py = 'python' }

Write-Output "Using python: $py"

Write-Output "Ensuring tooling is installed (pre-commit, black, isort, flake8, pytest...)"
& $py -m pip install --upgrade pip setuptools wheel
& $py -m pip install pre-commit black isort flake8 flake8-bugbear pytest

Write-Output "Running isort (auto-fix)"
& $py -m isort --profile black .

Write-Output "Running black (auto-fix)"
& $py -m black .

Write-Output "Running pre-commit hooks across all files"
# allow non-zero to continue so we can still run tests/commit fixes
& $py -m pre_commit run --all-files || Write-Output "pre-commit returned non-zero"

# Stage formatting changes if any
$porcelain = (git status --porcelain) -join "`n"
if ($porcelain.Trim()) {
    Write-Output "Detected changes after formatting. Staging changes..."
    git add -A
    if ($Commit) {
        git commit -m "Apply formatting fixes: isort/black" || Write-Output "No commit performed."
    } else {
        Write-Output "Formatting changes staged. Run: git commit -m 'Apply formatting fixes: isort/black' to commit."
    }
} else {
    Write-Output "No formatting changes detected."
}

Write-Output "Running test suite (pytest)"
& $py -m pytest -q

Write-Output "Finished run-fix-and-test.ps1"
