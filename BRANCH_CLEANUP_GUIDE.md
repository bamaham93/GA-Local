# Branch Cleanup Guide

This document identifies branches that have been merged into `main` and can be safely deleted.

## Summary

**Branches to Delete:** 2 branches identified  
**Last Updated:** 2026-01-26

## Merged Branches Ready for Deletion

The following branches have been merged into `main` and are no longer needed:

### 1. `copilot/adjust-buildsheet-page-layout`
- **Merged in:** PR #21 - "Fix buildsheet page 2 layout, canvas size mismatch, and table formatting"
- **Merged at:** 2026-01-26 01:48:13 UTC
- **SHA:** 9214aeed41a6c7209760c538f333eb3e59f25618
- **Status:** ✅ Safe to delete

### 2. `feature/buildsheet-options-page`
- **Merged in:** PR #11 - "Add options list page to buildsheet PDF for invoice verification"
- **Merged at:** 2026-01-19 19:33:08 UTC
- **SHA:** fe41fee7cc79feb300cd85dd0333cbd9fce714c1
- **Status:** ✅ Safe to delete

## Branches to Keep

The following branches should **NOT** be deleted:

### Active PR Branches
- `copilot/update-buildsheet-pdf-size` (PR #16 - open)
- `copilot/set-up-copilot-instructions` (PR #15 - open)
- `copilot/remove-dead-branches` (PR #26 - current cleanup PR)

### Work in Progress Branches
- `ai-contribution-guidelines` (no PR yet)
- `feature/table-text-spacing` (no PR yet)
- `search-feature` (no PR yet)

### Protected Branches
- `main` (default branch)

## How to Delete Remote Branches

### Option 1: Using GitHub Web Interface (Recommended)

1. Go to https://github.com/bamaham93/GA-Local/branches
2. Find each branch listed above in the "Merged branches" section
3. Click the trash icon next to each branch to delete it

### Option 2: Using Git Command Line

Run these commands from your local repository:

```bash
# Delete copilot/adjust-buildsheet-page-layout
git push origin --delete copilot/adjust-buildsheet-page-layout

# Delete feature/buildsheet-options-page
git push origin --delete feature/buildsheet-options-page
```

### Option 3: Using the Cleanup Script

A cleanup script is provided for your convenience:

```bash
chmod +x cleanup_branches.sh
./cleanup_branches.sh
```

## Previously Cleaned Branches

The following merged branches have already been deleted (good job!):

- `CI/CD`
- `Logging`
- `copilot/add-kit-shed-color-change`
- `copilot/add-location-specific-options`
- `copilot/fix-deploy-crosscut-workflow-errors`
- `copilot/fix-failing-tests-path-issue`
- `copilot/implement-search-feature`
- `copilot/setup-copilot-instructions`
- `copilot/update-inventory-page-formatting`
- `copilot/update-shed-pickup-dates`
- `copilot/update-shed-serial-to-unique-id`
- `copilot/update-sold-button-functionality`
- `table_mod`
- `worktree-2026-01-05T04-53-05`

## Verification

After deletion, you can verify that the branches are gone:

```bash
# List all remote branches
git branch -r

# Or visit the GitHub branches page
# https://github.com/bamaham93/GA-Local/branches
```

## Notes

- Always double-check that a PR is merged before deleting its branch
- The branch deletion is safe because all commits are preserved in the `main` branch
- You can restore a deleted branch if needed using its SHA
- GitHub automatically suggests branch deletion after PR merge - consider using that feature in the future

## Questions?

If you're unsure about deleting any branch, you can:
1. Check if there's an open PR for it
2. Review the commit history: `git log --oneline origin/<branch-name>`
3. Compare with main: `git log main..origin/<branch-name>`
