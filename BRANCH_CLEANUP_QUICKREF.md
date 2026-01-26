# Quick Branch Cleanup Reference

## TL;DR - What to Do

**Option 1: Use GitHub Web Interface (Easiest)**
1. Go to https://github.com/bamaham93/GA-Local/branches
2. Delete these branches:
   - `copilot/adjust-buildsheet-page-layout`
   - `feature/buildsheet-options-page`

**Option 2: Run Cleanup Script**

On Unix/Linux/macOS:
```bash
./cleanup_branches.sh
```

On Windows:
```powershell
.\cleanup_branches.ps1
```

**Option 3: Manual Git Commands**
```bash
git push origin --delete copilot/adjust-buildsheet-page-layout
git push origin --delete feature/buildsheet-options-page
```

## Why These Branches?

Both branches have been successfully merged into `main`:
- ✅ `copilot/adjust-buildsheet-page-layout` → PR #21 (merged 2026-01-26)
- ✅ `feature/buildsheet-options-page` → PR #11 (merged 2026-01-19)

## Full Documentation

See [BRANCH_CLEANUP_GUIDE.md](BRANCH_CLEANUP_GUIDE.md) for complete details.

## Notes

- All commits from these branches are preserved in `main`
- Deleted branches can be restored if needed using their SHA
- This cleanup helps keep the branch list manageable
