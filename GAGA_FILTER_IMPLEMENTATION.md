# GAGA Customer Code Filtering Implementation

## Summary
Modified the Shed Inventory Explorer to filter pipeline and "both" scopes to include ONLY sheds with "GAGA" customer codes. The filtering is normalized to handle variations in capitalization and whitespace.

## Changes Made

### 1. Modified File: `greenacres/reports/querying/inventory_explorer.py`

**Imports Added:**
- `Q` - For complex query conditions
- `Trim` - For normalizing whitespace
- `Upper` - For case-insensitive matching

**Function Modified: `build_queryset()`**

The function now applies different filtering logic based on the scope:

#### **Pipeline Scope** (`scope="pipeline"`)
- Shows only TO_ORDER and ORDERED sheds
- **NEW**: Filters to include ONLY sheds with customer_code "GAGA" (normalized)
- Before: All pipeline sheds were shown
- After: Only GAGA-coded pipeline sheds are shown

#### **Both Scope** (`scope="both"`)
- Shows INVENTORY + pipeline sheds (TO_ORDER and ORDERED)
- **NEW**: 
  - ALL INVENTORY sheds are included (no customer code filtering)
  - Only GAGA-coded TO_ORDER and ORDERED sheds are included
- Before: All sheds in these statuses were shown
- After: Inventory (all) + GAGA pipeline sheds only

#### **Inventory Scope** (`scope="inventory"`)
- **No change**: Shows all INVENTORY sheds regardless of customer code

#### **Sold Scope** (`scope="sold"`)
- **No change**: Shows all SOLD sheds regardless of customer code

### 2. New Test File: `greenacres/reports/tests/test_inventory_explorer_gaga_filter.py`

Comprehensive test suite with 9 tests covering:
- All scope types (inventory, pipeline, both, sold)
- Case-insensitive matching (GAGA, gaga, GaGa)
- Whitespace trimming (" GAGA ")
- Integration tests with the inventory_explorer view

## Normalization Details

Customer codes are normalized using Django ORM functions:
```python
Upper(Trim("customer_code"))
```

This means the following variations will all match:
- `GAGA`
- `gaga`
- `GaGa`
- ` GAGA ` (with leading/trailing spaces)
- `  gaga  `

## Testing

### Unit Tests
All tests pass (9 new tests + 21 existing tests):
```bash
cd /home/runner/work/GA-Local/GA-Local
source .venv/bin/activate
python greenacres/manage.py test reports.tests
```

### Manual Verification
Created test data and verified:
1. **Inventory scope**: Shows all 2 inventory sheds (GAGA + non-GAGA) ✓
2. **Pipeline scope**: Shows only 2 GAGA pipeline sheds (filters out non-GAGA) ✓
3. **Both scope**: Shows 4 sheds (2 inventory + 2 GAGA pipeline) ✓

## Database Schema
No database migrations required - uses existing `customer_code` field on `inventory.Shed` model.

## Backward Compatibility
- **Inventory scope**: No behavior change
- **Sold scope**: No behavior change
- **Pipeline scope**: Now filters to GAGA only (breaking change by design)
- **Both scope**: Now filters pipeline portion to GAGA only (breaking change by design)

## User Impact

### Who is affected?
Users viewing the Inventory Explorer with "Pipeline" or "Both" scopes selected.

### What changes?
- Pipeline view will only show sheds with GAGA customer codes
- Both view will show all inventory sheds AND GAGA-coded pipeline sheds
- Non-GAGA customer-coded sheds in TO_ORDER or ORDERED status will no longer appear in these views

### Why this change?
To focus the pipeline views on Green Acres GA (GAGA) inventory only, filtering out sheds for other customers or dealers.

## Notes
- The filter is applied at the database query level for efficiency
- The normalization (case/whitespace) ensures robust matching
- The implementation follows Django ORM best practices
- Tests ensure the filter works correctly across all variations
