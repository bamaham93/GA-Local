# GitHub Copilot / AI Agent Instructions — GA-Local

This document provides comprehensive guidance for GitHub Copilot and AI coding agents working on the GA-Local repository. Follow these instructions to ensure safe, consistent, and high-quality contributions.

## 📋 Project Overview

- **Project type**: Django 5.1.2 with Python 3.14 (nested package at `greenacres/greenacres`)
- **Architecture**: Monorepo containing multiple Django apps: `inventory`, `webtools`, `reports`, `schedule`, `delivery`, `accounts`, `conditions`, `leadtime`, `reference`, `todo`
- **Purpose**: Shed inventory management system for Green Acres Outdoor Living
- **Canonical entrypoint**: `greenacres/manage.py` (the repo root `manage.py` is a wrapper). For CI/automation, use `python -m greenacres.manage <cmd>` to avoid ambiguity.

## 🎯 Task Selection Guidelines

### ✅ Good Tasks for Copilot

These are tasks where Copilot can provide high-quality assistance:

- **Bug fixes** in existing app views, models, or forms that follow established patterns
- **Test coverage improvements** - adding unit tests for untested functions/classes
- **Code formatting and linting** - running `isort`, `black`, fixing `flake8` issues
- **Documentation updates** - improving docstrings, inline comments, or user-facing docs
- **Simple feature additions** - adding fields to models, creating simple views/templates
- **Refactoring for maintainability** - extracting repeated code, simplifying logic
- **Configuration updates** - adjusting settings, URL patterns, or app configs within established patterns
- **Logging improvements** - replacing `print()` statements with proper logging

### ❌ Tasks to Avoid or Escalate

These tasks require human judgment or are too complex for autonomous agent work:

- **Architectural changes** - major refactoring, changing core project structure
- **Security-critical changes** - authentication, authorization, encryption, secrets management
- **Production deployment** - changes to `deploy.sh`, `run_prod.sh`, or deployment workflows
- **Database migrations** with complex data transformations or backward-incompatible changes
- **External integration changes** - email systems, third-party APIs, payment processing
- **Performance-critical code** - database query optimization requiring profiling
- **Business logic changes** - inventory lifecycle rules, pricing, order management
- **Ambiguous requirements** - tasks without clear acceptance criteria or specifications

## 🔑 Key Files to Review

Before making changes that affect application behavior, review these files:

- **`greenacres/greenacres/settings.py`** — Runtime config, `INSTALLED_APPS`, `TEST_RUNNER`, `EMAIL_BACKEND`, caching. ⚠️ Note: `DEBUG=True` and hard-coded `SECRET_KEY` (development only)
- **`greenacres/greenacres/urls.py`** — Top-level URL routing; most app routes included here
- **`greenacres/manage.py`** — Canonical Django entrypoint used by developers
- **`run-fix-and-test.ps1`** — Primary Windows workflow for formatting, hooks, and tests
- **`requirements.txt`** — Dependency list (contains duplicates; be conservative with changes)
- **`CONTRIBUTING.md`** — Contribution rules, including AI-specific guidelines
- **`.pre-commit-config.yaml`** — Pre-commit hooks configuration
- **`greenacres/logging_config.py`** — Centralized logging configuration
- **`greenacres/runner.py`** — Custom test runner (`DiscoverOnlyInstalledAppsTestRunner`)

## 🛠️ Developer Workflows

Use these exact commands when working on the repository:

### Windows (Recommended Local Flow)

```powershell
# Initial setup
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Format, lint, and test
.\run-fix-and-test.ps1           # Run all checks
.\run-fix-and-test.ps1 -Commit   # Auto-commit formatting changes

# Run the application
python manage.py migrate
python manage.py runserver
```

### macOS/Linux

```bash
# Initial setup
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Format and test
python -m isort --profile black .
python -m black .
python -m pytest -q

# Run the application
python manage.py migrate
python manage.py runserver
```

### Testing

```bash
# Run all tests
python -m pytest -q
# OR
python manage.py test

# Run specific test file
python -m pytest greenacres/inventory/tests/test_models.py -v

# Run with coverage
python -m pytest --cov=greenacres --cov-report=html
```

## 🏗️ Project-Specific Conventions & Patterns

### Django Apps and Configuration

- **INSTALLED_APPS**: Mix of app names and explicit `Config` classes (e.g., `inventory.apps.InventoryConfig`). Use the same pattern when adding new apps
- **Templates**: Settings point to `greenacres/templates` and app-level `templates/`. Check `TEMPLATES[0]["DIRS"]` before changing template loading
- **Static files**: Served via WhiteNoise middleware in production
- **Database**: SQLite for development (`db.sqlite3`). ⚠️ **Never delete or overwrite database files**

### Code Patterns to Follow

- **Views**: Mix of function-based and class-based views. Match the style used in the same app
- **Models**: Use Django ORM best practices. Add `__str__` methods for readability
- **Forms**: Prefer Django forms for validation. See `inventory/forms.py` for examples
- **Logging**: Use `greenacres/logging_config.py` instead of `print()` statements
- **Long-running tasks**: Currently implemented inline (`inventory/buildsheet_tool.py`, `webtools/InventoryInterface.py`). Moving to background tasks (Celery/RQ) is a future roadmap item

### External Integrations

- **Email**: Postmark configured via `anymail` in `settings.py`. Be cautious when changing mail settings
- **PDF generation**: Uses ReportLab in `inventory/buildsheet_tool.py`
- **Web scraping**: Implemented in `webtools/InventoryInterface.py` with caching

## ⚠️ Common Pitfalls to Avoid

### Configuration Issues

- ❌ **Don't assume production-ready config**: `DEBUG=True`, SQLite, and hard-coded `SECRET_KEY` exist in settings
- ❌ **Manage.py confusion**: Repo root `manage.py` → `greenacres.greenacres.settings`, inner `greenacres/manage.py` → `greenacres.settings`. Use inner script for clarity
- ❌ **Missing environment variables**: For production changes, wire env vars and add secrets management

### Dependency Management

- ❌ **Duplicate dependencies**: `requirements.txt` has duplicated entries. When updating, check CI and tests
- ❌ **Unpinned upgrades**: Prefer minimal, pinned upgrades. Major version bumps need testing
- ✅ **Always get approval** before adding, removing, or modifying dependencies (per CONTRIBUTING.md)

### Data Safety

- ❌ **Never delete `db.sqlite3`** or other database files as part of testing or automation
- ❌ **Don't weaken test coverage** when refactoring code
- ✅ **Tests use ephemeral test databases** - Django creates/destroys these automatically

## 🧪 Testing Requirements

### Mandatory Testing Rules

1. **All new code must include tests** - No exceptions for new functions, views, or models
2. **Existing tests must pass** - Run `python -m pytest -q` before submitting changes
3. **Test coverage must not decrease** - Aim to improve coverage with each PR
4. **Use Django test patterns** - See existing tests in `greenacres/*/tests/` directories

### Test Runner Notes

- Settings use `TEST_RUNNER = "greenacres.runner.DiscoverOnlyInstalledAppsTestRunner"`
- Read `greenacres/runner.py` if tests behave unexpectedly
- Tests automatically use a separate test database

## 📝 Pre-Submission Checklist

Before submitting any changes, complete this checklist:

- [ ] Run `.\run-fix-and-test.ps1` (or at least `black`/`isort` and `pytest`)
- [ ] Read relevant settings and URL configurations to confirm app impact
- [ ] Ensure no credentials or secrets are committed
- [ ] Verify `DEBUG` settings remain development-only
- [ ] Add or update tests for changed functionality
- [ ] Update docstrings and comments if changing behavior
- [ ] Check that changes follow existing code patterns in the same app
- [ ] Verify no database files are modified or deleted
- [ ] Confirm dependencies are not changed without approval

## 🔒 Security and Safety Guidelines

### Restricted File Modifications

AI agents **must not directly modify** these sensitive files:

- `README.md` - Project documentation (requires manual review)
- `LICENSE` - Legal documentation
- `deploy.sh`, `run_prod.sh` - Deployment scripts
- `greenacres/greenacres/settings.py` - Core configuration (changes require careful review)
- `.github/workflows/` - CI/CD workflows (security-critical)
- Database files (`db.sqlite3`, backups)

### Security Best Practices

1. **No secrets in code**: Never commit API keys, passwords, or tokens
2. **Environment variables**: Use for sensitive configuration, not hard-coded values
3. **SQL injection prevention**: Always use Django ORM or parameterized queries
4. **XSS prevention**: Use Django's template auto-escaping; don't mark untrusted content as safe
5. **CSRF protection**: Keep CSRF middleware enabled, use `{% csrf_token %}` in forms
6. **Authentication/Authorization**: Don't bypass Django's auth system

### Dependency Security

- Always check for known vulnerabilities before adding dependencies
- Review security advisories for existing dependencies
- Get maintainer approval before updating critical dependencies

## 🤝 Working with Copilot: Best Practices

### Writing Good Issue Descriptions

When creating issues for Copilot to work on:

**Good Example:**
```
Title: Add unit tests for inventory model methods

Description:
Add unit tests for the Shed model in greenacres/inventory/models.py:
- Test the get_full_serial_number() method with various inputs
- Test the is_sold() property
- Test the get_status_display() method
- Aim for 90%+ coverage of model methods

Acceptance criteria:
- All tests pass with pytest
- Coverage report shows improvement
- Tests follow patterns in inventory/tests/test_models.py
```

**Bad Example:**
```
Title: Fix inventory

Description:
The inventory stuff isn't working right. Please fix it.
```

### Iterating Through PR Comments

- **Review Copilot's PRs** like you would any team member's work
- **Leave comments** tagging `@copilot` with specific change requests
- **Request clarification** if the approach doesn't match project patterns
- **Approve only after testing** - Run tests locally, check for regressions

### Communication Tips

- Be specific about file paths and line numbers
- Reference existing code patterns to follow
- Specify which tests to run to validate changes
- Mention any related issues or PRs

## 🚀 CI/CD Integration

### GitHub Actions Workflows

- **CI Workflow** (`.github/workflows/ci.yml`): Runs on every push and PR
- **Deploy Workflow** (`.github/workflows/deploy-prod.yml`): Production deployment
- **Pre-push hooks**: Block direct pushes to `main` branch

### CI Expectations

1. All tests must pass in CI before merge
2. Linting and formatting checks must pass
3. No new security vulnerabilities introduced
4. Branch must be up-to-date with main

### Feature Branch Workflow

1. Create feature branch from `main`
2. Open PR early (draft if not ready)
3. Push incremental commits as you work
4. Request review when ready
5. Address feedback through PR comments
6. Merge only after approval and passing CI

## 📚 Quick Reference Examples

### Example 1: Format and Fix Linting

```powershell
# Run full formatting and test workflow
.\run-fix-and-test.ps1 -Commit
```

### Example 2: Fix a View Bug

```python
# Before: Causes error when inventory is empty
def inventory_list(request):
    items = Shed.objects.all()
    return render(request, 'inventory/list.html', {'items': items[0]})

# After: Handles empty queryset
def inventory_list(request):
    items = Shed.objects.all()
    return render(request, 'inventory/list.html', {'items': items})
```

### Example 3: Add Logging

```python
# Before: Using print statements
def generate_buildsheet(shed):
    print(f"Generating buildsheet for {shed}")
    # ... PDF generation code

# After: Using proper logging
import logging
logger = logging.getLogger(__name__)

def generate_buildsheet(shed):
    logger.info(f"Generating buildsheet for shed {shed.serial_number}")
    # ... PDF generation code
```

## 🔍 Troubleshooting

### Common Issues and Solutions

**Issue**: Tests fail with "No such table" error
- **Solution**: Run `python manage.py migrate` to apply migrations

**Issue**: Import errors for Django apps
- **Solution**: Check that app is in `INSTALLED_APPS` in settings.py

**Issue**: Pre-commit hooks fail
- **Solution**: Run `python -m pre_commit install` and `python -m pre_commit run --all-files`

**Issue**: Formatting differences between CI and local
- **Solution**: Ensure you're using the same versions of `black` and `isort` as in CI

**Issue**: Tests pass locally but fail in CI
- **Solution**: Check for environment-specific dependencies or settings

## 🎓 Learning Resources

### Repository Documentation

- `README.md` - Project overview, features, quick start
- `CONTRIBUTING.md` - Detailed contribution guidelines
- `greenacres/greenacres/settings.py` - Application configuration
- Individual app `README` files (if they exist)

### Django Resources

- [Django Documentation](https://docs.djangoproject.com/)
- [Django Best Practices](https://django-best-practices.readthedocs.io/)
- [Two Scoops of Django](https://www.feldroy.com/books/two-scoops-of-django-3-x) (recommended reading)

### Testing Resources

- [pytest Documentation](https://docs.pytest.org/)
- [Django Testing Documentation](https://docs.djangoproject.com/en/stable/topics/testing/)

## 🔄 AI-Specific Rules (from CONTRIBUTING.md)

### Review and Approval Process

- ✅ **Human review required**: All AI-generated code must be submitted as a PR
- ✅ **Flagging**: PRs must be flagged `[AI-Generated]` in the title or description
- ✅ **Approval**: Human maintainer must approve before merge
- ✅ **Testing**: Changes must pass all automated tests

### Autonomy Limitations

- ❌ **Cannot close issues** independently
- ❌ **Cannot merge PRs** autonomously  
- ❌ **Cannot modify dependencies** without prior approval
- ✅ **Can propose** issue breakdowns and code changes
- ✅ **Can draft** documentation and test improvements

### Feature Branch Requirements

- Always use feature branches for new work
- Never push experimental changes directly to `main`
- Open PR early to show work in progress
- Use meaningful branch names (e.g., `feature/add-inventory-tests`)

## 💡 Getting Help

### When to Ask for Clarification

- Task requirements are ambiguous or underspecified
- Need access to production data or credentials
- Unsure about architectural decisions
- Task involves security-critical changes
- Blocked by missing information or permissions

### How to Ask Questions

Create a comment in the relevant issue or PR:
```
@maintainer I need clarification on [specific aspect]:
- What is the expected behavior when [scenario]?
- Should I use [approach A] or [approach B]?
- Where can I find [information needed]?
```

## 📖 Additional Context

### Roadmap Items

These are planned for the future (don't implement without explicit request):
- Status change logging
- Vinyl buildsheet support
- Clearance scraping improvements
- Two-step buildsheet review enhancements
- PDF report generation for sold sheds
- Background task workers (Celery/RQ)
- Drag-and-drop buildsheet layout editor

### Known Technical Debt

- `requirements.txt` has duplicate entries (planned cleanup)
- SQLite for development (PostgreSQL recommended for production)
- Hard-coded `SECRET_KEY` in settings (needs env var)
- Some functions use `print()` instead of logging (gradual migration)
- Heavy scraping/PDF operations run inline (should move to background tasks)

---

**Last Updated**: 2026-01-25

**Questions or Suggestions?** Open an issue or tag a maintainer in a PR comment.
