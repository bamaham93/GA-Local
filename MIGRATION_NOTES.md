# Migration Notes

**Table of Contents**
- [Recent Migration History](#recent-migration-history)
- [Migration Best Practices and Guidelines](#migration-best-practices-and-guidelines)
  - [Critical Rule](#critical-rule-always-use-django-migration-tools)
  - [Why This Matters](#why-this-matters)
  - [The Correct Workflow](#the-correct-workflow)
  - [What NOT To Do](#what-not-to-do)
  - [Common Scenarios](#common-scenarios)
  - [Checking Migration Status](#checking-migration-status)
  - [Troubleshooting](#troubleshooting)
  - [Example: Migration 0041 Fix](#example-migration-0041-fix)
  - [Adding New Fields](#adding-new-fields-step-by-step)

---

## Recent Migration History

## 2026-01-26: High-traffic index additions
- Added indexes on `inventory.TruckLoad` for `pickup_date` and `received_date`.
- Added composite indexes on `inventory.Shed` for `(status, pickup_date)`, `(status, load)`, and `(status, door_location)`.
- Related migration: `inventory.0034_add_high_traffic_indexes`.

---

## Migration Best Practices and Guidelines

### Critical Rule: ALWAYS Use Django Migration Tools

**⚠️ IMPORTANT**: All database schema changes MUST be made through Django's migration system. Never manually modify the database schema using SQL, database tools, or direct database access.

### Why This Matters

1. **Reproducibility**: Migrations ensure that all environments (development, testing, production) have identical database schemas
2. **Version Control**: Migration files are tracked in git, providing a complete history of schema changes
3. **Rollback Safety**: Django migrations can be reversed if needed
4. **Team Synchronization**: Other developers can apply the same changes by running migrations
5. **Deployment Consistency**: Production deployments apply the same migrations that were tested in development

### The Correct Workflow

#### Making Schema Changes

1. **Modify the model** in your Django code (e.g., `models.py`)
2. **Create a migration**:
   ```bash
   cd greenacres
   python manage.py makemigrations
   ```
3. **Review the migration file** that was created in `migrations/`
4. **Test the migration** locally:
   ```bash
   python manage.py migrate
   ```
5. **Commit the migration file** to git:
   ```bash
   git add inventory/migrations/XXXX_*.py
   git commit -m "Add migration for new field"
   ```
6. **Push to repository** so others can use it

#### Applying Migrations (All Environments)

On any machine (dev, test, prod), simply run:
```bash
cd greenacres
python manage.py migrate
```

This ensures all environments stay synchronized.

### What NOT To Do

❌ **Never** manually create/modify database tables or columns using:
- SQL commands (`ALTER TABLE`, `CREATE TABLE`, etc.)
- Database GUI tools (pgAdmin, MySQL Workbench, DB Browser for SQLite)
- Direct database file modifications
- Custom scripts that bypass Django's migration system

❌ **Never** skip migrations or apply them selectively in production while applying different ones in development

❌ **Never** modify migration files after they've been applied to any environment

### Common Scenarios

#### Scenario: Need to add a new field
✅ **Correct**: Modify the model, run `makemigrations`, test, commit the migration file
❌ **Wrong**: Add the column directly in the database

#### Scenario: Production database is missing a column
✅ **Correct**: Run `python manage.py migrate` to apply pending migrations
❌ **Wrong**: Manually add the column with SQL

#### Scenario: Migration conflict or error
✅ **Correct**: Fix the migration file, test it, then apply it
❌ **Wrong**: Apply part of the migration manually and skip the rest

### Checking Migration Status

To see which migrations have been applied:
```bash
python manage.py showmigrations
```

Applied migrations show `[X]`, pending ones show `[ ]`.

### Troubleshooting

If you encounter migration errors:

1. **Check which migrations are applied**: `python manage.py showmigrations`
2. **Never fix by manual SQL** - instead, create a new migration that handles the edge case
3. **For conflicting migrations**: Create a custom RunPython migration that checks state before modifying
4. **Document any special cases** in the migration file with comments

### Example: Migration 0041 Fix

This repository had a production error because migration 0041 tried to rename indexes that didn't exist in production. The fix was to:
1. Modify the migration to check if indexes exist before renaming
2. Use `RunPython` with custom logic instead of `RenameIndex`
3. Test in multiple scenarios to ensure it works with and without existing indexes

See `greenacres/inventory/migrations/0041_add_contained_in_shed_field.py` for the implementation.

### Adding New Fields (Step-by-Step)

When adding new fields to models:
1. Update the model in `models.py`
2. Create a migration: `python manage.py makemigrations`
3. Review the generated migration file
4. Apply the migration: `python manage.py migrate`
5. Test that the field works as expected
6. Commit BOTH the model changes AND the migration file to git
7. Other team members/environments run `python manage.py migrate` to sync
