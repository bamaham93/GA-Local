# Date Field Reference - Inventory System

## Overview

This document provides a comprehensive reference for all date-related fields in the GA-Local inventory system, explaining their purpose and relationships.

## TruckLoad Model

### Fields

| Field | Type | Nullable | Description | Used For |
|-------|------|----------|-------------|----------|
| `year` | IntegerField | No | Year of the load | Organization/filtering |
| `load_number` | IntegerField | No | Sequential load number for the year | Identification |
| `pickup_date` | DateField | Yes | **When the load is scheduled to be picked up from manufacturer** | Scheduling, auto-propagates to sheds |
| `received_date` | DateField | Yes | **When the load actually arrives at the location** | Tracking completion, calendar events |
| `notes` | TextField | Yes | Additional notes about the load | General information |

### Date Field Workflow

```
┌─────────────────────────────────────────────────────────────┐
│ TruckLoad Lifecycle                                          │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  1. Load Created                                              │
│     └─> pickup_date: NULL                                     │
│     └─> received_date: NULL                                   │
│                                                               │
│  2. Pickup Scheduled                                          │
│     └─> pickup_date: 2025-11-20 ✅                           │
│     └─> received_date: NULL                                   │
│     └─> 🔄 Auto-propagates to all sheds on this load        │
│                                                               │
│  3. Load Picked Up (in transit)                              │
│     └─> pickup_date: 2025-11-20 ✅                           │
│     └─> received_date: NULL                                   │
│                                                               │
│  4. Load Arrives                                              │
│     └─> pickup_date: 2025-11-20 ✅                           │
│     └─> received_date: 2025-11-23 ✅                         │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### Constraints

- `received_date` must be >= `pickup_date` (enforced by database constraint)
- `year` + `load_number` must be unique (enforced by unique constraint)

## Shed Model

### Date Fields

| Field | Type | Nullable | Description | Set By |
|-------|------|----------|-------------|--------|
| `order_date` | DateField | Yes | When the shed was ordered | Manual entry |
| `pickup_date` | DateField | Yes | When the shed will be/was picked up | Auto-propagated from TruckLoad OR manual override |

### Pickup Date Propagation

When a shed is assigned to a TruckLoad:

```
┌─────────────────────────────────────────────────────────────┐
│ Shed Pickup Date Behavior                                    │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  Shed.pickup_date can be:                                     │
│                                                               │
│  1. NULL (blank)                                              │
│     └─> Will be set when load.pickup_date is set             │
│                                                               │
│  2. Same as load.pickup_date                                  │
│     └─> Will follow changes to load.pickup_date              │
│                                                               │
│  3. Custom date (different from load)                         │
│     └─> Will NOT change when load.pickup_date changes        │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

## CalendarEvent Model (Schedule App)

### Event Types for TruckLoads

| Kind | Source Field | Description |
|------|--------------|-------------|
| `LOAD_PICKUP` | TruckLoad.pickup_date | Scheduled pickup event |
| `LOAD_ARRIVAL` | TruckLoad.received_date | Actual arrival event |

### Auto-Sync

Calendar events are automatically created/updated/deleted when TruckLoad dates change:
- Setting `pickup_date` → Creates/updates LOAD_PICKUP event
- Clearing `pickup_date` → Deletes LOAD_PICKUP event
- Setting `received_date` → Creates/updates LOAD_ARRIVAL event
- Clearing `received_date` → Deletes LOAD_ARRIVAL event

## Frequently Asked Questions

### Q: Is there an "estimated arrival" field?

**A: No.** The system currently uses:
- `pickup_date` - Scheduled pickup (planning phase)
- `received_date` - Actual arrival (completion)

There is no separate "estimated arrival" field. The `received_date` is set only when the load actually arrives.

### Q: How do I track when a load is expected to arrive?

**Current approach:**
1. You can use the `pickup_date` + transit time to estimate arrival
2. The `notes` field on TruckLoad can store estimated arrival information
3. Calendar events show both pickup and arrival dates once set

**If you need dedicated estimated arrival tracking:**
- Add a new `estimated_arrival_date` field to TruckLoad model
- This would allow tracking both estimated and actual arrival

### Q: What's the difference between pickup_date and received_date?

```
┌───────────────┐     Transit     ┌────────────────┐
│  pickup_date  │  ────────────>  │ received_date  │
│               │                 │                │
│  At Mfg Site  │                 │ At Our Location│
└───────────────┘                 └────────────────┘
```

- `pickup_date` = When we get it FROM the manufacturer
- `received_date` = When it arrives AT our location

### Q: Can a shed have a different pickup date than its load?

**Yes!** Sheds can have custom pickup dates. This is useful for:
- Individual shed delivery requirements
- Split deliveries
- Special customer arrangements

Custom dates are preserved during load date changes.

### Q: What happens if I change a load's pickup date?

The system automatically updates all sheds on that load where:
1. The shed's pickup_date is NULL, OR
2. The shed's pickup_date equals the old load date

Sheds with custom dates are NOT affected.

## Common Workflows

### Setting Up a New Load for Pickup

```python
# Create the load
load = TruckLoad.objects.create(
    year=2025,
    load_number=5
)

# Schedule the pickup
load.pickup_date = date(2025, 11, 20)
load.save()
# ✅ All sheds on this load now have pickup_date = 2025-11-20

# Load arrives 3 days later
load.received_date = date(2025, 11, 23)
load.save()
# ✅ Calendar event created for arrival
```

### Setting a Custom Pickup Date for One Shed

```python
# Get a shed from the load
shed = Shed.objects.get(serial="LS264001")

# Set custom date (different from load)
shed.pickup_date = date(2025, 12, 1)
shed.save()
# ✅ This shed will keep its custom date even if load date changes
```

### Finding Loads Ready for Pickup

```python
# Loads with pickup scheduled but not yet received
loads = TruckLoad.objects.filter(
    pickup_date__isnull=False,
    received_date__isnull=True
)
```

### Finding Loads That Have Arrived

```python
# Loads that have been received
loads = TruckLoad.objects.filter(
    received_date__isnull=False
)
```

## Related Documentation

- [PICKUP_DATE_PROPAGATION.md](PICKUP_DATE_PROPAGATION.md) - Detailed guide on automatic date propagation
- `inventory/models.py` - Model definitions
- `inventory/signals.py` - Signal handlers for propagation
- `schedule/models.py` - Calendar event model
- `schedule/services.py` - Calendar sync logic

## Database Schema

```sql
-- TruckLoad table
CREATE TABLE inventory_truckload (
    id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    load_number INTEGER NOT NULL,
    pickup_date DATE,
    received_date DATE,
    notes TEXT,
    CONSTRAINT uniq_truckload_year_number UNIQUE (year, load_number),
    CONSTRAINT chk_received_after_pickup CHECK (
        received_date IS NULL OR
        (pickup_date IS NOT NULL AND pickup_date <= received_date)
    )
);

-- Shed table (date fields only)
CREATE TABLE inventory_shed (
    id INTEGER PRIMARY KEY,
    order_date DATE,
    pickup_date DATE,
    load_id INTEGER REFERENCES inventory_truckload(id),
    -- ... other fields
);
```

---

**Last Updated**: January 2026  
**Related Files**: `inventory/models.py`, `inventory/signals.py`, `schedule/models.py`
