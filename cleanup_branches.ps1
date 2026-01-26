# Branch Cleanup Script for GA-Local Repository (PowerShell)
# This script deletes merged branches that are no longer needed
# Generated: 2026-01-26

$ErrorActionPreference = "Stop"

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "GA-Local Branch Cleanup Script" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""

# Branches to delete (merged into main)
$branchesToDelete = @(
    "copilot/adjust-buildsheet-page-layout",
    "feature/buildsheet-options-page"
)

# Function to check if branch exists
function Test-BranchExists {
    param([string]$branch)
    $result = git ls-remote --heads origin $branch 2>$null
    return $result -ne $null -and $result -ne ""
}

# Function to check if branch is merged
function Test-BranchMerged {
    param([string]$branch)
    
    try {
        # Fetch latest changes
        git fetch origin main --quiet 2>$null
        
        # Get merge base and branch head
        $mergeBase = git merge-base origin/main origin/$branch 2>$null
        $branchHead = git rev-parse origin/$branch 2>$null
        
        # If merge base equals branch head, the branch is merged
        return $mergeBase -eq $branchHead
    }
    catch {
        return $false
    }
}

Write-Host "This script will delete the following merged branches:" -ForegroundColor Yellow
Write-Host ""
foreach ($branch in $branchesToDelete) {
    Write-Host "  - $branch" -ForegroundColor White
}
Write-Host ""

# Ask for confirmation
$confirmation = Read-Host "Do you want to proceed with deletion? (yes/no)"

if ($confirmation -ne "yes") {
    Write-Host "Cleanup cancelled by user." -ForegroundColor Yellow
    exit 0
}

Write-Host ""
Write-Host "Starting branch cleanup..." -ForegroundColor Cyan
Write-Host ""

# Track results
$deletedCount = 0
$skippedCount = 0
$errorCount = 0

# Delete each branch
foreach ($branch in $branchesToDelete) {
    Write-Host "Processing: " -NoNewline
    Write-Host $branch -ForegroundColor Yellow
    
    # Check if branch exists
    if (-not (Test-BranchExists $branch)) {
        Write-Host "  ✓ Branch already deleted (not found on remote)" -ForegroundColor Green
        $skippedCount++
        Write-Host ""
        continue
    }
    
    # Verify branch is merged
    if (Test-BranchMerged $branch) {
        Write-Host "  ✓ Branch is merged into main" -ForegroundColor Green
    }
    else {
        Write-Host "  ✗ WARNING: Branch does not appear to be merged!" -ForegroundColor Red
        $forceDelete = Read-Host "  Delete anyway? (yes/no)"
        if ($forceDelete -ne "yes") {
            Write-Host "  → Skipping $branch" -ForegroundColor Yellow
            $skippedCount++
            Write-Host ""
            continue
        }
    }
    
    # Delete the branch
    try {
        git push origin --delete $branch 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "  ✓ Successfully deleted $branch" -ForegroundColor Green
            $deletedCount++
        }
        else {
            throw "Git command failed"
        }
    }
    catch {
        Write-Host "  ✗ Failed to delete $branch" -ForegroundColor Red
        Write-Host "    Error: $_" -ForegroundColor Red
        $errorCount++
    }
    
    Write-Host ""
}

# Print summary
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "Cleanup Summary" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "Deleted:      " -NoNewline
Write-Host "$deletedCount branches" -ForegroundColor Green
Write-Host "Skipped:      " -NoNewline
Write-Host "$skippedCount branches" -ForegroundColor Yellow
Write-Host "Errors:       " -NoNewline
Write-Host "$errorCount branches" -ForegroundColor Red
Write-Host ""

if ($errorCount -gt 0) {
    Write-Host "Some branches could not be deleted. Check the output above for details." -ForegroundColor Red
    exit 1
}
elseif ($deletedCount -gt 0) {
    Write-Host "Branch cleanup completed successfully!" -ForegroundColor Green
    Write-Host ""
    Write-Host "You can verify the deletion by running:"
    Write-Host "  git fetch --prune origin"
    Write-Host "  git branch -r"
    exit 0
}
else {
    Write-Host "No branches were deleted." -ForegroundColor Yellow
    exit 0
}
