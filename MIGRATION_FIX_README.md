# Fix for OperationalError: no such column: inventory_shed.contained_in_shed_id

## Problem
The production environment was experiencing the following error:
```
OperationalError at /inventory/
no such column: inventory_shed.contained_in_shed_id
```

## Root Cause
The `Shed` model in the codebase has a `contained_in_shed` field (added in migration `0041_add_contained_in_shed_field.py`), but this migration was not applied to the production database. This caused a mismatch between the model definition and the actual database schema.

## Solution
Apply all pending Django migrations to the production database to create the missing column.

### For Production Deployment

Run the following command in your production environment:

```bash
cd /path/to/GA-Local/greenacres
python manage.py migrate inventory
```

Or to apply all migrations across all apps:

```bash
cd /path/to/GA-Local/greenacres
python manage.py migrate
```

### Verification

After running migrations, verify they were applied successfully:

```bash
python manage.py showmigrations inventory
```

All inventory migrations should show `[X]` instead of `[ ]`.

### What the Migration Does

Migration `0041_add_contained_in_shed_field.py` adds:
1. A `contained_in_shed` field to the `Shed` model (self-referential ForeignKey)
2. A `contained_in_shed` field to the `ShadeStructure` model (ForeignKey to Shed)
3. Updates index names for better organization

This field allows tracking kit sheds that are contained within larger built sheds during shipping.

## Testing

The fix has been verified by:
1. Applying all migrations to a fresh database
2. Testing that `Shed.objects.all()` queries work without errors
3. Testing the self-referential relationship functionality
4. Running all `ShedModelTest` tests (all pass)

## Prevention

To avoid this issue in the future:
1. Always run `python manage.py migrate` after pulling code changes
2. Check for pending migrations with `python manage.py showmigrations`
3. Include migration status checks in your deployment process
