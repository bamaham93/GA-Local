# Quick Deployment Reference

## 🚀 Fast Track: Deploy ShadeStructure Changes

For developers who need quick deployment steps.

### ⚡ Dev Instance - 5 Steps

```bash
# 1. Backup database (optional but recommended)
cp db.sqlite3 db.sqlite3.backup.$(date +%Y%m%d)

# 2. Get the code
git checkout copilot/add-shade-structure-class
git pull

# 3. Activate virtualenv
source .venv/bin/activate  # Linux/Mac
# .venv\Scripts\Activate.ps1  # Windows

# 4. Run migrations
python manage.py migrate

# 5. Restart server
python manage.py runserver
```

### ✅ Verify It Worked

```bash
# Quick test in Django shell
python manage.py shell -c "from inventory.models import ShadeStructure; print('✓ ShadeStructure ready!')"
```

Then visit: `http://localhost:8000/admin/inventory/shadestructure/`

### 🏭 Production Instance

```bash
cd /home/bamaham93/Documents/GA-Local
./deploy.sh
```

### 🔄 Rollback If Needed

```bash
python manage.py migrate inventory 0033
```

### 📚 Full Documentation

See [DEPLOYMENT_GUIDE.md](./DEPLOYMENT_GUIDE.md) for complete instructions, troubleshooting, and details.

---

## 📦 What's New

- **ShadeStructure model**: Track pavilions, pergolas, gazebos
- **TruckLoad integration**: Assign structures to loads
- **Flexible dimensions**: Any width/length values
- **Customer tracking**: Customer code field
- **4 new migrations**: 0034, 0035, 0036, 0037

---

## ⚠️ Known Issues

✅ Migration index error: **FIXED** in migration 0037

---

**Quick Reference Version:** 1.0
