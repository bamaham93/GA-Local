# API Changes Summary

## Changes Implemented

This document summarizes the changes made to the GA-Local REST API based on user requirements.

### 1. Removed Cash Audit Endpoint

**Requirement:** Remove cash audits from the API completely.

**Changes Made:**
- Removed `/api/cashaudits/` endpoint
- Removed `CashAuditViewSet` from `api/views.py`
- Removed `CashAuditSerializer` from `api/serializers.py`
- Removed CashAudit router registration from `api/urls.py`
- Removed all CashAudit test cases
- Updated documentation to remove all references to cash audits

**Result:** The `/api/cashaudits/` endpoint now returns a 404 error. Cash audit data is no longer accessible via the API.

---

### 2. Added 6-Month Data Retention Filter

**Requirement:** Only return recent, current, and future data. Once data is 6 months old, it should not be returned.

**Changes Made:**
- Added `get_six_months_ago()` helper function to calculate 6-month cutoff
- Modified `TruckLoadViewSet.get_queryset()` to filter by `pickup_date`
- Modified `ShedViewSet.get_queryset()` to filter by `order_date` and `pickup_date`
- Filters include:
  - Data from last 6 months (180 days)
  - Future dates
  - Null dates for current year items

**Default Behavior:**
- TruckLoads: Only returns loads with pickup_date within last 6 months or future
- Sheds: Only returns sheds with order_date or pickup_date within last 6 months or future

---

### 3. Added `include_old` Query Parameter

**Requirement:** Create a boolean flag to enable/disable the date filter.

**Changes Made:**
- Added `include_old` query parameter to both TruckLoadViewSet and ShedViewSet
- Parameter accepts: `true`, `false`, or omitted (defaults to `false`)
- When `include_old=true`, returns ALL historical data without date filtering
- When `include_old=false` or omitted, applies 6-month filter (default behavior)

**Usage Examples:**
```bash
# Default - 6-month filter applied
GET /api/truckloads/
GET /api/sheds/

# Include all historical data
GET /api/truckloads/?include_old=true
GET /api/sheds/?include_old=true

# Explicitly apply filter
GET /api/truckloads/?include_old=false
GET /api/sheds/?include_old=false

# Combine with other parameters
GET /api/sheds/?status=inv&include_old=true
```

---

## API Endpoints Summary

### Current Endpoints (5 total)

1. **`/api/truckloads/`** - Truck loads with shed counts (6-month filter, optional)
2. **`/api/sheds/`** - Shed inventory (6-month filter, optional)
3. **`/api/events/`** - Calendar events (no date filter)
4. **`/api/leadtimes/`** - Vendor lead times (no date filter)
5. **`/api/serialaliases/`** - Serial number mappings (no date filter)

### Removed Endpoints

- **`/api/cashaudits/`** - ❌ Removed (returns 404)

---

## Testing

### Test Coverage: 21 tests (all passing)

**New Tests Added:**
1. `test_truckload_old_data_filtered()` - Verifies old data is filtered out
2. `test_truckload_recent_data_included()` - Verifies recent data is included
3. `test_truckload_include_old_parameter()` - Tests include_old parameter
4. `test_shed_old_data_filtered()` - Verifies old shed data is filtered out
5. `test_shed_recent_data_included()` - Verifies recent shed data is included
6. `test_shed_include_old_parameter()` - Tests include_old parameter

**Test Results:**
```
Ran 21 tests in 1.353s
OK - All tests passing
```

---

## Manual Testing Results

### Test Scenario: Date Filtering

**Test Data:**
- Recent truckload: 2026 Load #100 (30 days old)
- Old truckload: 2025 Load #200 (240 days old)

**Results:**

| Request | Expected | Actual | Status |
|---------|----------|--------|--------|
| `GET /api/truckloads/` | 1 result (recent only) | 1 result | ✅ Pass |
| `GET /api/truckloads/?include_old=true` | 2 results (all) | 2 results | ✅ Pass |
| `GET /api/truckloads/?include_old=false` | 1 result (recent only) | 1 result | ✅ Pass |

### Test Scenario: Cash Audit Removal

| Request | Expected | Actual | Status |
|---------|----------|--------|--------|
| `GET /api/cashaudits/` | 404 Not Found | 404 Not Found | ✅ Pass |
| `GET /api/` (root) | No cashaudits in list | No cashaudits in list | ✅ Pass |

---

## Documentation Updates

### Files Updated:

1. **API_DOCUMENTATION.md**
   - Removed Cash Audits section
   - Added 6-month data retention policy to overview
   - Added `include_old` parameter documentation
   - Updated TruckLoad and Shed endpoint descriptions
   - Added usage examples for include_old parameter
   - Updated data access policy

2. **API_IMPLEMENTATION_SUMMARY.md**
   - Updated endpoint count (6 → 5)
   - Updated test count (17 → 21)
   - Removed cash audit references
   - Added 6-month retention policy notes
   - Updated security section

---

## Migration Notes

### For API Consumers

**Breaking Change:** The `/api/cashaudits/` endpoint has been removed and will return 404.

**Action Required:** 
- Remove any code that accesses the cashaudits endpoint
- No alternative endpoint is provided for this data

**New Feature:** Use `include_old=true` parameter to access historical data:
```bash
# Old way (always returned all data)
GET /api/truckloads/

# New way (default returns last 6 months)
GET /api/truckloads/

# To get all historical data like before
GET /api/truckloads/?include_old=true
```

### Backward Compatibility

**Non-Breaking Changes:**
- Default behavior now filters to 6 months (but this aligns with the business requirement)
- `include_old=true` parameter is optional and backward compatible
- All other endpoints remain unchanged

---

## Performance Implications

### Positive Impact:
- Default API responses are smaller (only 6 months of data)
- Reduced query time for default requests
- Less data transfer for typical use cases

### Neutral Impact:
- `include_old=true` queries have same performance as before
- Database indexes remain effective with date filtering

---

## Security Impact

### Improved Security:
- Cash audit financial data no longer exposed via API
- Reduced surface area for data leakage
- Historical data not exposed by default

### Security Audit:
- ✅ CodeQL scan: 0 vulnerabilities
- ✅ No sensitive data in public endpoints
- ✅ Proper permission controls maintained

---

## Summary

All requirements have been successfully implemented:

✅ **Removed:** Cash audit endpoint completely removed
✅ **Added:** 6-month data retention filter (default behavior)
✅ **Added:** `include_old` parameter for flexible data access
✅ **Tested:** 21 tests passing, manual testing confirms functionality
✅ **Documented:** Complete documentation updates
✅ **Secure:** No security vulnerabilities introduced

The API now provides focused, recent data by default while maintaining flexibility to access historical data when needed via the `include_old` parameter.
