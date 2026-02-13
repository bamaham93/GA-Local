# Truck Load Validation and Notification System - Timing and Triggers

## Executive Summary

The truck load validation and notification system runs **automatically in real-time** when items (sheds or shade structures) are assigned to a load. There is **no scheduled task or cron job** - the validation happens immediately during user interaction.

---

## When Does the Code Run?

### Primary Trigger: Item Assignment to Load

**Location**: `greenacres/delivery/views.py` - `reassign_shed()` function (line 219)

**When it runs**: Every time a user assigns or reassigns a shed or shade structure to a truck load via the web interface.

**User Actions that trigger validation**:
1. Assigning a shed to the top deck of a load
2. Assigning a shed to the lower deck of a load
3. Moving a shed from one deck to another
4. Assigning a shade structure to a load

**What happens** (lines 260-272):
```python
# After item is assigned to load...

# 1. Validate the load
validator = LoadValidator()
failures = validator.validate_load(load)

# 2. Create notifications for any validation failures
for failure in failures:
    NotificationService.create(
        message=failure.message,
        severity=failure.severity,
        category="load_validation",
        user=request.user,
        context_object=load,
    )
```

**Flow**:
```
User Action (assign item to load)
    ↓
reassign_shed() view is called (POST request)
    ↓
Item saved with new load assignment
    ↓
LoadValidator.validate_load() runs immediately
    ↓
Validation failures detected (if any)
    ↓
Notification created for each failure
    ↓
Notification appears in user's UI (toast notification)
```

---

## Validation Rules Applied

### Current Rules

**MaxLoadLengthRule** (default: 52 feet maximum)
- **Location**: `greenacres/delivery/validators.py` (line 52)
- **What it checks**: Total effective length of all items on the load
- **Calculation includes**:
  - Base length of each item (uses kit dimensions if available)
  - Standard margin: +0.5 feet per item
  - NED margin: +0.25 feet (only for sheds with NED flag)
- **Result**: Creates a "warning" notification if total exceeds 52 feet

**Example validation failure notification**:
```
"Load 2026 Load #99 total length is 61.5 feet, which exceeds the maximum of 52 feet. This load requires special handling."
```

---

## Architecture Components

### 1. Validation System
**File**: `greenacres/delivery/validators.py`

- **ValidationRule** (line 21): Abstract base class for all validation rules
- **MaxLoadLengthRule** (line 52): Implements 52-foot length limit check
- **LoadValidator** (line 116): Service that runs all validation rules

### 2. Notification System
**File**: `greenacres/notifications/services.py`

- **NotificationService**: Creates and manages user notifications
  - Stores notifications in database
  - Links notifications to specific objects (like TruckLoad)
  - Associates with specific users

### 3. Integration Point
**File**: `greenacres/delivery/views.py` (line 219)

- **reassign_shed()**: View that handles item assignment
  - Validates the load after every assignment
  - Creates notifications for validation failures
  - Returns immediately (synchronous operation)

---

## User Experience

### What Users See

1. **Immediate feedback**: User assigns an item to a load
2. **Real-time notification**: Toast notification appears in lower-right corner if validation fails
3. **Persistent warning**: Notification remains until user manually dismisses it
4. **Visual indicators**:
   - ⚠️ Warning icon for load violations
   - Colored header based on severity
   - Time-ago display (e.g., "2m ago")

### Where Notifications Appear

**Frontend**: `greenacres/notifications/templates/notifications/toasts.html`
- Included in base template: `greenacres/templates/base.html`
- Appears on every page after notification is created
- Fixed position in lower-right corner

### API Endpoints

- **GET** `/notifications/api/` - Fetch active notifications
- **POST** `/notifications/<id>/dismiss/` - Dismiss notification

---

## There is NO Scheduled/Background Processing

### Important Notes

❌ **No cron jobs**: The system does not run on a schedule
❌ **No background workers**: No Celery, Redis Queue, or similar
❌ **No batch processing**: Validation is not run in batches

✅ **Real-time only**: Validation runs synchronously during user actions
✅ **On-demand**: Triggered by user interaction with the load planner
✅ **Immediate feedback**: Users see results within milliseconds

---

## Management Command (Manual Only)

There IS a management command for syncing calendar events, but it does **NOT** perform validation or create notifications:

**File**: `greenacres/schedule/management/commands/sync_truckload_events.py`

**Purpose**: Create/update calendar events for truck load pickup/arrival dates
- **Not automatic**: Must be run manually
- **Not validation-related**: Only syncs calendar events
- **Usage**: `python manage.py sync_truckload_events`

---

## Related Signals (Calendar Events Only)

**File**: `greenacres/inventory/signals.py`

There ARE Django signals that run when TruckLoad objects are saved:
- **truckload_saved** (line 117): Syncs calendar events when load is saved
- **_propagate_pickup_date** (line 92): Updates shed pickup dates when load dates change
- **_capture_old_pickup_date** (line 76): Tracks old pickup dates for comparison

**Important**: These signals do **NOT** perform validation or create notifications. They only:
1. Update calendar events
2. Propagate pickup dates to sheds

---

## Summary Table

| Event | When | What Happens | Where |
|-------|------|--------------|-------|
| **Item assigned to load** | User action (real-time) | ✅ Validation runs<br>✅ Notifications created | `delivery/views.py:219` |
| **Load saved** | When TruckLoad model saved | Calendar event sync<br>Pickup date propagation | `inventory/signals.py:117` |
| **Manual command** | Administrator runs command | Calendar event sync only | `manage.py sync_truckload_events` |
| **Scheduled task** | Never (doesn't exist) | ❌ No scheduled validation | N/A |

---

## Future Enhancements (Not Yet Implemented)

Potential future triggers that could be added:
- Scheduled nightly validation of all loads
- Validation when load dates are changed
- Validation when shed dimensions are modified
- Email notifications for critical violations
- Background validation queue for complex rules

---

## Technical Details

### Request Flow
```
POST /delivery/assign/<shed_id>/<deck>/
    ↓
@require_POST decorator validates HTTP method
    ↓
reassign_shed(request, shed_id, deck)
    ↓
Find shed or shade structure (lines 224-234)
    ↓
Validate deck parameter (lines 236-237)
    ↓
Extract load_id from referer URL (lines 248-251)
    ↓
Save item with new load assignment (lines 252-258)
    ↓
Run LoadValidator.validate_load() (lines 261-262)
    ↓
Create notifications for failures (lines 265-272)
    ↓
Return HTTP 200 OK
```

### Database Queries
1. **SELECT**: Fetch shed/shade structure by ID
2. **SELECT**: Fetch TruckLoad by ID
3. **UPDATE**: Save item with new load assignment
4. **SELECT**: Fetch all items on load (for validation)
5. **INSERT**: Create notification(s) if validation fails

**Performance**: Typically completes in <100ms

---

## Configuration

### Validation Settings
**File**: `greenacres/delivery/validators.py`

- **MAX_FEET**: 52 feet (line 59)
- **Severity**: "warning" (non-blocking, line 59)
- **STANDARD_MARGIN**: 0.5 feet (`delivery/services/load_planner.py`)
- **NED_MARGIN**: 0.25 feet (additional for NED items)

### Notification Settings
**File**: `greenacres/greenacres/settings.py`

- **INSTALLED_APPS**: Must include `"notifications"` app
- **No environment variables**: System is always enabled

---

## Debugging and Testing

### Check if Validation is Running

1. **View function**: Add logging to `reassign_shed()` in `delivery/views.py`
2. **Validator**: Add logging to `validate_load()` in `delivery/validators.py`
3. **Database**: Query `notifications_notification` table for recent entries

### Manual Testing

```python
# In Django shell
from inventory.models import TruckLoad, Shed
from delivery.validators import LoadValidator

# Get a load
load = TruckLoad.objects.get(year=2026, load_number=1)

# Run validation
validator = LoadValidator()
failures = validator.validate_load(load)

# Check results
print(f"Found {len(failures)} validation failures")
for failure in failures:
    print(f"  - {failure.message}")
```

### Unit Tests

**Location**: `greenacres/delivery/tests/test_load_validators.py`
- Tests MaxLoadLengthRule
- Tests LoadValidator service
- Tests with sheds, shade structures, kits, and NED margins

**Run tests**:
```bash
python manage.py test delivery.tests.test_load_validators
```

---

## Documentation References

- **NOTIFICATION_SYSTEM.md**: Complete notification system documentation
- **API_DOCUMENTATION.md**: REST API endpoints including `/api/truckloads/`
- **README.md**: Project overview and quick start
- **CONTRIBUTING.md**: Development guidelines and testing requirements

---

## Questions and Answers

### Q: Can I disable validation temporarily?
**A**: No built-in toggle exists. You would need to comment out lines 260-272 in `delivery/views.py`.

### Q: Can I change the 52-foot limit?
**A**: Yes, modify `max_feet` parameter in `MaxLoadLengthRule()` (line 59 of `validators.py`).

### Q: Do notifications get sent via email?
**A**: No, currently only in-app toast notifications. Email could be added as a future enhancement.

### Q: What happens to old notifications?
**A**: They persist in the database until manually dismissed by the user. No automatic cleanup.

### Q: Can I add custom validation rules?
**A**: Yes! Create a new class inheriting from `ValidationRule` and add it to `LoadValidator.rules`.

---

## Contact

For questions about this system, see the main README or CONTRIBUTING guide.

Last updated: 2026-02-13
