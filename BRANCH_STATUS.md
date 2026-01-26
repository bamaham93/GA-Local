# Branch Status Overview

```
GA-Local Repository - Branch Status (2026-01-26)
═══════════════════════════════════════════════════

MERGED BRANCHES (Ready for Deletion) 🗑️
├── copilot/adjust-buildsheet-page-layout
│   └── PR #21 merged on 2026-01-26
└── feature/buildsheet-options-page
    └── PR #11 merged on 2026-01-19

ACTIVE BRANCHES (Keep) ✅
├── main (default branch)
├── copilot/remove-dead-branches (PR #26 - this PR)
├── copilot/update-buildsheet-pdf-size (PR #16)
└── copilot/set-up-copilot-instructions (PR #15)

WORK IN PROGRESS BRANCHES (Keep) 🚧
├── ai-contribution-guidelines
├── feature/table-text-spacing
└── search-feature

PREVIOUSLY CLEANED BRANCHES ✓
(14 branches already deleted - good job!)
├── CI/CD
├── Logging
├── table_mod
├── worktree-2026-01-05T04-53-05
├── copilot/add-kit-shed-color-change
├── copilot/add-location-specific-options
├── copilot/fix-deploy-crosscut-workflow-errors
├── copilot/fix-failing-tests-path-issue
├── copilot/implement-search-feature
├── copilot/setup-copilot-instructions
├── copilot/update-inventory-page-formatting
├── copilot/update-shed-pickup-dates
├── copilot/update-shed-serial-to-unique-id
└── copilot/update-sold-button-functionality
```

## Statistics

| Category | Count |
|----------|-------|
| Total Active Branches | 9 |
| Merged (to delete) | 2 |
| Active PRs | 3 |
| WIP Branches | 3 |
| Protected Branches | 1 |
| Previously Cleaned | 14 |

## Branch Health Score: 📊 88% Clean

The repository is in good shape! Only 2 out of 9 active branches need cleanup.

## Quick Actions

**To clean up now:**
```bash
# Option 1: Use the script
./cleanup_branches.sh

# Option 2: Manual deletion
git push origin --delete copilot/adjust-buildsheet-page-layout
git push origin --delete feature/buildsheet-options-page
```

**To verify branches:**
```bash
# List all remote branches
git branch -r

# Check which branches are merged
git branch -r --merged origin/main
```

---

For detailed information, see:
- [BRANCH_CLEANUP_GUIDE.md](BRANCH_CLEANUP_GUIDE.md) - Full documentation
- [BRANCH_CLEANUP_QUICKREF.md](BRANCH_CLEANUP_QUICKREF.md) - Quick reference
