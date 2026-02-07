# Deployment Guide: ShadeStructure Feature

This guide explains how to deploy the new ShadeStructure feature to your development or production instance.

## 📦 What's Being Deployed

This deployment adds a new **ShadeStructure** model to track shade structures (pavilions, pergolas, gazebos) with the following capabilities:

- Track shade structures separately from sheds
- Associate shade structures with truck loads
- Manage customer codes and flexible dimensions
- Track kit information for structures
- Admin interface for managing shade structures

### New Features
- **ShadeStructure Model**: Track pavilions, pergolas, gazebos, and custom structures
- **TruckLoad Integration**: Assign shade structures to truck loads (like sheds)
- **Flexible Dimensions**: Width and length accept any values (not restricted to choices)
- **Customer Tracking**: Customer code field for each structure
- **Shape Types**: Dodecagon, Octagon, Oval, Rectangle
- **Kit Support**: Track kit dimensions separately from structure dimensions

### Database Changes
Four new migrations will be applied:
- `0034_shadestructure.py` - Creates initial ShadeStructure table
- `0035_shadestructure_customer_code_and_more.py` - Adds customer_code and flexible dimensions
- `0036_rename_shape_add_structure_style.py` - Separates structure style from geometric shape
- `0037_shadestructure_load.py` - Adds TruckLoad relationship

---

## 🚀 Deployment Steps for Dev Instance

### Prerequisites
- Git access to the repository
- Python 3.14+ with virtualenv
- Write access to the database
- Admin access to restart services (if applicable)

### Step 1: Backup Your Database (Recommended)

Before making any changes, back up your database:

```bash
# For SQLite (development)
cp db.sqlite3 db.sqlite3.backup.$(date +%Y%m%d_%H%M%S)

# For PostgreSQL (production)
pg_dump your_database_name > backup_$(date +%Y%m%d_%H%M%S).sql
```

### Step 2: Pull the Latest Code

```bash
cd /path/to/GA-Local
git fetch origin
git checkout copilot/add-shade-structure-class  # Or merge to your branch
git pull origin copilot/add-shade-structure-class
```

**Alternative:** If merging to main:
```bash
git checkout main
git merge origin/copilot/add-shade-structure-class
```

### Step 3: Update Dependencies (if needed)

Activate your virtual environment and ensure all dependencies are up to date:

```bash
# On Linux/macOS
source .venv/bin/activate

# On Windows PowerShell
.venv\Scripts\Activate.ps1

# Update dependencies
pip install -r requirements.txt
```

### Step 4: Run Migrations

**⚠️ CRITICAL**: Always apply database migrations using Django's migration system. Never manually modify the database schema.

Apply the new database migrations:

```bash
# From repo root
python manage.py migrate

# OR from greenacres directory
cd greenacres
python manage.py migrate
```

> **Important**: This step ensures the database schema stays in sync with the code. All schema changes must go through Django migrations to maintain consistency across development, testing, and production environments. See `MIGRATION_NOTES.md` for detailed best practices.

**Expected Output:**
```
Running migrations:
  Applying inventory.0034_shadestructure... OK
  Applying inventory.0035_shadestructure_customer_code_and_more... OK
  Applying inventory.0036_rename_shape_add_structure_style... OK
  Applying inventory.0037_shadestructure_load... OK
```

### Step 5: Verify the Deployment

Check that the ShadeStructure model is available:

```bash
python manage.py shell
```

```python
from inventory.models import ShadeStructure, TruckLoad

# Verify the model exists
print(f"ShadeStructure model: {ShadeStructure}")

# Create a test structure
structure = ShadeStructure(
    customer_code="TEST",
    width="10",
    length="12",
    structure_style=ShadeStructure.StructureStyle.PAVILION,
    shape=ShadeStructure.Shape.RECTANGLE
)
print(f"Test structure: {structure}")

# Exit without saving
exit()
```

### Step 6: Restart Development Server

Restart your development server to pick up the changes:

```bash
# Stop the current server (Ctrl+C if running in foreground)

# Start the server
python manage.py runserver

# Or if using Gunicorn
sudo systemctl restart crosscut  # Production deployment
```

### Step 7: Access the Admin Interface

1. Navigate to `http://localhost:8000/admin/` (or your server URL)
2. Log in with your admin credentials
3. Look for "Shade structures" in the Inventory section
4. Click to verify you can create/view shade structures

---

## 🏭 Production Deployment

For production deployment, use the existing deployment script:

```bash
cd /home/bamaham93/Documents/GA-Local
./deploy.sh
```

This script will:
1. Fetch and reset to the latest code
2. Install dependencies
3. Run migrations automatically
4. Collect static files
5. Restart the Gunicorn service

**Note:** Make sure to merge your changes to the `main` branch first if the production script deploys from main.

---

## 🧪 Testing the Deployment

### Test 1: Create a Shade Structure

Via Django Admin:
1. Go to Admin → Inventory → Shade structures
2. Click "Add Shade Structure"
3. Fill in:
   - Width: 12
   - Length: 16
   - Structure style: Pavilion
   - Shape: Octagon
   - Customer code: TEST001
4. Save and verify it appears in the list

### Test 2: Associate with Truck Load

1. Create or select a TruckLoad
2. Edit a ShadeStructure
3. Select the TruckLoad in the "Load" dropdown
4. Save
5. Verify the TruckLoad admin shows the shade structure count

### Test 3: Run Automated Tests

```bash
# Run all ShadeStructure tests
python manage.py test inventory.tests.test_shade_structure

# Should see output like:
# Ran 18 tests in 0.018s
# OK
```

---

## 🔄 Rollback Procedure

If you need to rollback the deployment:

### Option 1: Rollback Migrations

```bash
# Rollback to before ShadeStructure was added
python manage.py migrate inventory 0033_alter_shed_customer_code_alter_shed_roofing_color_and_more

# This will unapply migrations 0034-0037
```

### Option 2: Restore from Backup

```bash
# For SQLite
cp db.sqlite3.backup.YYYYMMDD_HHMMSS db.sqlite3

# For PostgreSQL
psql your_database_name < backup_YYYYMMDD_HHMMSS.sql
```

### Option 3: Revert Code Changes

```bash
# Revert to previous commit
git checkout main  # Or your previous branch
git pull origin main
python manage.py migrate  # Migrations will automatically rollback
```

---

## ❓ Troubleshooting

### Migration Error: "no index named inventory_s_structu_1a2b3c_idx"

**Status:** FIXED in migration 0037

This error has been resolved. The problematic index rename operation was removed from migration 0037. If you encounter this error, ensure you have the latest version of migration 0037.

### Error: "no such table: inventory_shadestructure"

**Cause:** Migrations haven't been applied yet.

**Solution:** Run `python manage.py migrate`

### Error: "duplicate key value violates unique constraint"

**Cause:** Trying to create a duplicate entry.

**Solution:** Check that customer_code, dimensions, and other fields don't create duplicates if there are unique constraints.

### Admin doesn't show Shade Structures

**Cause:** Django cache or server not restarted.

**Solutions:**
1. Clear Django cache: `python manage.py clear_cache` (if available)
2. Restart server: Stop and restart `python manage.py runserver`
3. Hard refresh browser: Ctrl+F5 or Cmd+Shift+R

### Test Failures

If tests fail after deployment:

```bash
# Run tests with verbose output
python manage.py test inventory.tests.test_shade_structure -v 2

# Check for specific error messages
```

---

## 📋 Migration Details

### Migration 0034: Initial ShadeStructure
- Creates ShadeStructure table
- Fields: width, length, shape (with choices), kit, kit_width, kit_length
- Indexes on shape and (width, length)

### Migration 0035: Customer Code & Flexible Dimensions
- Adds customer_code field
- Removes choices constraint from width, length, kit_width, kit_length
- Adds customer_code index

### Migration 0036: Structure Style & Shape Separation
- Renames shape → structure_style
- Removes "Louvered" option
- Adds new shape field (Dodecagon, Octagon, Oval, Rectangle)
- Data migration preserves existing records

### Migration 0037: TruckLoad Relationship
- Adds load ForeignKey to TruckLoad
- Uses SET_NULL on delete
- Enables shade structures to be tracked with truck loads

---

## 📞 Support

If you encounter issues not covered in this guide:

1. Check the migration files in `greenacres/inventory/migrations/`
2. Review recent commits: `git log --oneline -10`
3. Check Django logs for detailed error messages
4. Run tests to identify specific failures
5. Contact the development team with:
   - Error message
   - Steps to reproduce
   - Migration status: `python manage.py showmigrations inventory`

---

## ✅ Post-Deployment Checklist

- [ ] Database backup created
- [ ] Code pulled from repository
- [ ] Virtual environment activated
- [ ] Dependencies updated (if needed)
- [ ] Migrations applied successfully
- [ ] Server restarted
- [ ] Admin interface accessible
- [ ] ShadeStructure creation works
- [ ] TruckLoad relationship works
- [ ] Tests passing
- [ ] Documentation updated (if needed)

---

**Deployment Version:** 1.0
**Last Updated:** February 5, 2026
**Branch:** copilot/add-shade-structure-class
