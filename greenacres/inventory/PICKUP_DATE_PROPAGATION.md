# Pickup Date Propagation Feature

## Overview

The GA-Local inventory system includes **automatic pickup date propagation** from TruckLoad to Shed models. When you set or change a pickup date on a TruckLoad, the system automatically updates the pickup dates of all sheds assigned to that load.

## How It Works

### Implementation Details

The feature is implemented using Django signals in `greenacres/inventory/signals.py`:

1. **Pre-save Signal** (`_capture_old_pickup_date`):
   - Captures the current pickup_date value before saving a TruckLoad
   - Stores it as `__old_pickup_date` attribute for comparison

2. **Post-save Signal** (`_propagate_pickup_date`):
   - Compares the old and new pickup_date values
   - Updates related sheds based on the following rules

### Propagation Rules

#### Rule 1: Setting or Changing Pickup Date

When a TruckLoad's `pickup_date` is set or changed:

```python
load.pickup_date = date(2025, 11, 20)
load.save()
```

**Result**: Updates all sheds where:
- `shed.pickup_date` is `NULL` (blank), OR
- `shed.pickup_date` equals the old load date

**Example**:
- Shed A: pickup_date = None → Updated to 2025-11-20 ✅
- Shed B: pickup_date = None → Updated to 2025-11-20 ✅
- Shed C: pickup_date = 2025-12-15 (custom) → Preserved ✅

#### Rule 2: Clearing Pickup Date

When a TruckLoad's `pickup_date` is cleared:

```python
load.pickup_date = None
load.save()
```

**Result**: Clears pickup_date only on sheds that exactly matched the old load date

**Example** (assuming old load date was 2025-11-20):
- Shed A: pickup_date = 2025-11-20 → Cleared to None ✅
- Shed B: pickup_date = 2025-11-20 → Cleared to None ✅
- Shed C: pickup_date = 2025-12-15 (custom) → Preserved ✅

#### Rule 3: Custom Dates Are Preserved

Sheds with custom pickup dates (dates that differ from the current load date) are **never** automatically changed. This allows for:
- Individual shed scheduling
- Exceptions for specific delivery requirements
- Manual overrides

## Usage Examples

### Via Django Admin

1. Go to the TruckLoad admin page
2. Select a TruckLoad
3. Set or change the `pickup_date` field
4. Save the TruckLoad
5. All related sheds are automatically updated

### Via Code

```python
from inventory.models import TruckLoad, Shed
from datetime import date

# Get the load
load = TruckLoad.objects.get(year=2025, load_number=5)

# Set pickup date - this automatically updates all assigned sheds
load.pickup_date = date(2025, 11, 20)
load.save()

# Verify propagation
for shed in load.shed_set.all():
    print(f"{shed.serial}: {shed.pickup_date}")
```

### Setting Custom Dates on Individual Sheds

```python
# Set a custom date on a specific shed
shed = Shed.objects.get(serial="LS264001")
shed.pickup_date = date(2025, 12, 1)  # Different from load date
shed.save()

# This shed will now be excluded from automatic updates
# when the load's pickup_date changes
```

## Test Coverage

The feature has comprehensive test coverage in `inventory/tests/test_pickup_date_propagation.py`:

- ✅ `test_sets_pickup_date_on_blank_sheds_when_load_date_set`
- ✅ `test_updates_sheds_equal_to_old_date_when_load_date_changes`
- ✅ `test_clearing_load_date_clears_only_matching_sheds`

All tests pass successfully.

## Database Queries

The implementation uses efficient bulk updates to minimize database queries:

```python
# Single query to update multiple sheds
Shed.objects.filter(load=instance)\
    .filter(Q(pickup_date__isnull=True) | Q(pickup_date=old_date))\
    .update(pickup_date=new_date)
```

## FAQ

### Q: What happens if I manually set a pickup date on a shed?

**A**: Manual dates are preserved as long as they differ from the current load date. If you want a shed to follow the load's date again, set its pickup_date to match the load's current date.

### Q: Can I disable this feature?

**A**: The signals are registered in `inventory/signals.py`. To disable, you would need to disconnect the signals, but this is not recommended as it's core functionality.

### Q: Does this work in bulk operations?

**A**: Yes! The signals fire on every TruckLoad save, whether it's a single save or part of a bulk operation via admin actions.

### Q: What if I delete a TruckLoad?

**A**: Sheds have `on_delete=models.SET_NULL` for the load field, so they keep their pickup dates but are no longer associated with a load.

### Q: Is there logging for these changes?

**A**: Currently, the propagation happens transparently. Consider adding logging to `signals.py` if you need an audit trail of date changes.

## Related Models

- `TruckLoad` (models.py): Represents a truck delivery with year, load_number, and pickup_date
- `Shed` (models.py): Has a ForeignKey to TruckLoad and its own pickup_date field

## Future Enhancements

Potential improvements to consider:

1. **Audit Trail**: Log when pickup dates are automatically updated
2. **UI Indicators**: Show in admin which sheds have custom vs. propagated dates
3. **Bulk Override**: Admin action to reset all shed dates to match load
4. **Email Notifications**: Notify when pickup dates change for scheduled loads

## Technical Details

**Signal Priority**: Post-save signals fire in registration order. The pickup propagation signal runs before the calendar sync signal.

**Performance**: Uses bulk updates, so propagating to 50 sheds requires the same number of queries as propagating to 1 shed (approximately 2-3 queries total).

**Transaction Safety**: All operations are atomic within Django's transaction management.

---

**Last Updated**: January 2026  
**Implemented By**: Django signals in `inventory/signals.py`  
**Test Location**: `inventory/tests/test_pickup_date_propagation.py`
