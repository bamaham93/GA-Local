#!/bin/bash

# Branch Cleanup Script for GA-Local Repository
# This script deletes merged branches that are no longer needed
# Generated: 2026-01-26

set -e  # Exit on error

echo "=========================================="
echo "GA-Local Branch Cleanup Script"
echo "=========================================="
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Branches to delete (merged into main)
BRANCHES_TO_DELETE=(
    "copilot/adjust-buildsheet-page-layout"
    "feature/buildsheet-options-page"
)

# Function to check if branch exists
branch_exists() {
    git ls-remote --heads origin "$1" | grep -q "$1"
}

# Function to check if branch is merged
is_merged() {
    local branch=$1
    # Fetch latest changes
    git fetch origin main --quiet
    
    # Check if the branch is merged into main
    # This compares the merge-base of the branch with its current state
    local merge_base=$(git merge-base origin/main origin/$branch 2>/dev/null || echo "")
    local branch_head=$(git rev-parse origin/$branch 2>/dev/null || echo "")
    
    if [ "$merge_base" = "$branch_head" ]; then
        return 0  # Branch is merged
    else
        return 1  # Branch is not merged
    fi
}

echo "This script will delete the following merged branches:"
echo ""
for branch in "${BRANCHES_TO_DELETE[@]}"; do
    echo "  - $branch"
done
echo ""

# Ask for confirmation
read -p "Do you want to proceed with deletion? (yes/no): " confirmation

if [ "$confirmation" != "yes" ]; then
    echo -e "${YELLOW}Cleanup cancelled by user.${NC}"
    exit 0
fi

echo ""
echo "Starting branch cleanup..."
echo ""

# Track results
deleted_count=0
skipped_count=0
error_count=0

# Delete each branch
for branch in "${BRANCHES_TO_DELETE[@]}"; do
    echo -e "Processing: ${YELLOW}$branch${NC}"
    
    # Check if branch exists
    if ! branch_exists "$branch"; then
        echo -e "  ${GREEN}✓${NC} Branch already deleted (not found on remote)"
        ((skipped_count++))
        echo ""
        continue
    fi
    
    # Verify branch is merged
    if is_merged "$branch"; then
        echo -e "  ${GREEN}✓${NC} Branch is merged into main"
    else
        echo -e "  ${RED}✗${NC} WARNING: Branch does not appear to be merged!"
        read -p "  Delete anyway? (yes/no): " force_delete
        if [ "$force_delete" != "yes" ]; then
            echo -e "  ${YELLOW}→${NC} Skipping $branch"
            ((skipped_count++))
            echo ""
            continue
        fi
    fi
    
    # Delete the branch
    if git push origin --delete "$branch"; then
        echo -e "  ${GREEN}✓${NC} Successfully deleted $branch"
        ((deleted_count++))
    else
        echo -e "  ${RED}✗${NC} Failed to delete $branch"
        ((error_count++))
    fi
    
    echo ""
done

# Print summary
echo "=========================================="
echo "Cleanup Summary"
echo "=========================================="
echo -e "Deleted:      ${GREEN}$deleted_count${NC} branches"
echo -e "Skipped:      ${YELLOW}$skipped_count${NC} branches"
echo -e "Errors:       ${RED}$error_count${NC} branches"
echo ""

if [ $error_count -gt 0 ]; then
    echo -e "${RED}Some branches could not be deleted. Check the output above for details.${NC}"
    exit 1
elif [ $deleted_count -gt 0 ]; then
    echo -e "${GREEN}Branch cleanup completed successfully!${NC}"
    echo ""
    echo "You can verify the deletion by running:"
    echo "  git fetch --prune origin"
    echo "  git branch -r"
    exit 0
else
    echo -e "${YELLOW}No branches were deleted.${NC}"
    exit 0
fi
