# User Notification System - Implementation Summary

## Overview
Implemented a persistent, user-facing notification system with load validation rules for the GA-Local Django application. The system provides toast-style notifications in the lower-right corner with manual dismissal.

## Architecture

### 1. Notifications App
**Location**: `greenacres/notifications/`

**Components**:
- **Model** (`models.py`): `Notification` model with:
  - Message, severity (info/warning/error), category
  - User relationship (nullable for system-wide notifications)
  - GenericForeignKey for context linking to any model
  - Dismissed state with timestamp tracking
  - Optimized database indexes

- **Service** (`services.py`): `NotificationService` providing:
  - `create()` - Create notifications
  - `get_active()` - Query active notifications with filters
  - `dismiss()` - Dismiss individual notifications
  - `dismiss_all()` - Bulk dismissal
  - `get_count()` - Count active notifications

- **Views** (`views.py`): API endpoints:
  - `/notifications/api/` - GET active notifications as JSON
  - `/notifications/<id>/dismiss/` - POST to dismiss notification

- **Admin** (`admin.py`): Full admin interface with:
  - List display, filtering, and search
  - Bulk dismiss/un-dismiss actions
  - Read-only timestamp fields

### 2. Frontend Toast Component
**Location**: `greenacres/notifications/templates/notifications/toasts.html`

**Features**:
- Bootstrap 5 toast component
- Positioned in lower-right corner (fixed)
- Auto-loads notifications on page load via AJAX
- Manual dismissal with X button
- Severity-based styling (emoji icons, colored headers)
- Time-ago display (e.g., "2m ago")
- No auto-hide (manual dismissal only)

**Integration**: Included in `greenacres/templates/base.html`

### 3. Load Validation System
**Location**: `greenacres/delivery/validators.py`

**Components**:
- **ValidationRule**: Abstract base class for validation rules
- **MaxLoadLengthRule**: Validates loads don't exceed 52 feet
  - Calculates effective length with margins
  - Handles kit dimensions
  - Supports NED margin adjustments
  - Works with Sheds and ShadeStructures
- **LoadValidator**: Service that runs all validation rules
  - Pluggable rule registry
  - Returns list of validation failures
  - Gets all items (sheds + shade structures) from load

### 4. Integration
**Location**: `greenacres/delivery/views.py`

**Hook Point**: `reassign_shed()` function
- Validates load after item assignment
- Creates notifications for validation failures
- Links notification to load (context_object)
- Associates with current user

## Usage Examples

### Create a Notification
```python
from notifications.services import NotificationService

NotificationService.create(
    message="Load exceeds maximum length",
    severity="warning",
    category="load_validation",
    user=request.user,
    context_object=load
)
```

### Query Active Notifications
```python
# User-specific and system-wide
active = NotificationService.get_active(user=request.user)

# Filter by category
load_warnings = NotificationService.get_active(
    user=request.user,
    category="load_validation"
)
```

### Add New Validation Rule
```python
from delivery.validators import ValidationRule, ValidationResult

class MaxHeightRule(ValidationRule):
    def __init__(self, max_height=14.0):
        super().__init__(severity="warning")
        self.max_height = max_height
    
    def validate(self, load, items):
        # Validation logic here
        if violation:
            return ValidationResult(
                passed=False,
                message="Height exceeds limit",
                severity=self.severity,
                rule_name=self.name
            )
        return None

# Use it
validator = LoadValidator(rules=[
    MaxLoadLengthRule(),
    MaxHeightRule(),
])
```

## Testing

### Test Coverage
- **25 tests total** - All passing ✅
- **15 notification tests**: Model, service, filtering, dismissal
- **10 validator tests**: Length rules, kit dimensions, NED margins, shade structures

### Run Tests
```bash
python manage.py test notifications.tests delivery.tests.test_load_validators
```

## Database Schema

### Notification Table
```sql
- id (AutoField, PK)
- message (TextField)
- severity (CharField: info/warning/error)
- category (CharField, indexed)
- user_id (ForeignKey to User, nullable, indexed)
- content_type_id (ForeignKey to ContentType, nullable)
- object_id (PositiveIntegerField, nullable)
- dismissed (BooleanField, indexed)
- created_at (DateTimeField, auto_now_add, indexed)
- dismissed_at (DateTimeField, nullable)

Indexes:
- (user, dismissed, created_at)
- (category, dismissed)
- (severity, dismissed)
```

## API Endpoints

### GET /notifications/api/
Returns active notifications for logged-in user
```json
{
  "notifications": [
    {
      "id": 1,
      "message": "Load 2026 Load #99 total length is 61.5 feet...",
      "severity": "warning",
      "category": "load_validation",
      "created_at": "2026-02-13T18:58:34.030219+00:00"
    }
  ]
}
```

### POST /notifications/<id>/dismiss/
Dismisses notification by ID
```json
{
  "status": "success",
  "message": "Notification dismissed"
}
```

## Configuration

### Settings
Added to `INSTALLED_APPS` in `greenacres/greenacres/settings.py`:
```python
INSTALLED_APPS = [
    ...
    "notifications",
    ...
]
```

### URLs
Added to `greenacres/greenacres/urls.py`:
```python
urlpatterns = [
    ...
    path("notifications/", include("notifications.urls")),
]
```

## Future Enhancements

The system is designed to be extensible:

1. **Additional Validation Rules**:
   - MaxHeightRule (height limits)
   - MaxWeightRule (weight limits)
   - RequiredDocumentationRule (special permits)
   - ComplianceRule (regulatory checks)

2. **Notification Features**:
   - Email notifications for critical alerts
   - Notification preferences per user
   - Notification history/archive
   - Batch operations (mark all as read)
   - Priority levels

3. **UI Enhancements**:
   - Notification center dropdown in navbar
   - Badge counter showing unread count
   - Sound alerts for critical notifications
   - Desktop notifications (browser API)

## Notes

- System is **non-blocking** by design (warnings, not errors)
- Future blocking validations can use `severity="error"` and prevent actions
- All notifications persist across sessions until manually dismissed
- Context linking allows navigation to related objects from notifications
- Validation runs on item assignment, not load creation
