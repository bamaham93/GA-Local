# GA-Local REST API Documentation

## Overview

The GA-Local REST API provides read-only access to inventory, scheduling, lead time, and other data for integration with external applications. The API uses token-based authentication for secure access to sensitive data.

## Base URL

```
http://your-domain.com/api/
```

## Authentication

The API supports two authentication methods:

### 1. Token Authentication (Recommended for external applications)

First, obtain a token:

```bash
curl -X POST http://your-domain.com/api/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"username": "your_username", "password": "your_password"}'
```

Response:
```json
{
  "token": "your-auth-token-here"
}
```

Then use the token in subsequent requests:

```bash
curl -H "Authorization: Token your-auth-token-here" \
     -H "Accept: application/json" \
     http://your-domain.com/api/endpoint/
```

### 2. Session Authentication

If you're already logged into the Django admin or web interface, you can use session authentication to browse the API through your web browser.

## Endpoints

### 1. TruckLoads

**Endpoint:** `/api/truckloads/`

**Methods:** GET, HEAD, OPTIONS

**Authentication:** Optional (Read-only access without authentication)

**Description:** Lists all truck loads with shed inventory.

**Example Request:**
```bash
curl -H "Accept: application/json" http://your-domain.com/api/truckloads/
```

**Example Response:**
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "year": 2025,
      "load_number": 1,
      "pickup_date": "2025-01-15",
      "received_date": null,
      "notes": "",
      "shed_count": 5
    }
  ]
}
```

**Individual TruckLoad:**
```bash
curl -H "Accept: application/json" http://your-domain.com/api/truckloads/1/
```

**Get sheds for a specific truckload:**
```bash
curl -H "Accept: application/json" http://your-domain.com/api/truckloads/1/sheds/
```

---

### 2. Sheds

**Endpoint:** `/api/sheds/`

**Methods:** GET, HEAD, OPTIONS

**Authentication:** Optional (Read-only access without authentication)

**Description:** Lists all sheds in inventory.

**Filtering:**
- `?status=inv` - Filter by status (wl, toord, ordd, inv, sold)
- `?width=12` - Filter by width
- `?length=20` - Filter by length
- `?style=M` - Filter by style
- `?load=1` - Filter by truckload ID

**Searching:**
- `?search=TEST-001` - Search by serial or customer code

**Ordering:**
- `?ordering=order_date` - Order by field (prefix with `-` for descending)

**Example Request:**
```bash
curl -H "Accept: application/json" \
     "http://your-domain.com/api/sheds/?status=inv&width=12"
```

**Example Response:**
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "serial": "TEST-001",
      "customer_code": null,
      "width": "12",
      "length": "20",
      "style": "M",
      "NED": false,
      "status": "inv",
      "siding_painted": true,
      "siding_color": "Whi",
      "trim_color": "Brown",
      "shutter_color": null,
      "door_color": null,
      "roofing_color": "DBla",
      "door_location": "gable",
      "load": {
        "id": 1,
        "year": 2025,
        "load_number": 1,
        "pickup_date": "2025-01-15",
        "received_date": null,
        "notes": "",
        "shed_count": 1
      },
      "load_id": null,
      "notes": "",
      "order_date": "2025-01-10",
      "pickup_date": null,
      "planner_assigned_deck": false
    }
  ]
}
```

---

### 3. Calendar Events

**Endpoint:** `/api/events/`

**Methods:** GET, HEAD, OPTIONS

**Authentication:** Optional (Read-only access without authentication)

**Description:** Lists scheduled events (load pickups, arrivals, etc.).

**Filtering:**
- `?kind=LOAD_PICKUP` - Filter by event kind (LOAD_PICKUP, LOAD_ARRIVAL, OTHER)
- `?status=CONFIRMED` - Filter by status (TENTATIVE, CONFIRMED, DONE, CANCELED)
- `?truckload=1` - Filter by truckload ID

**Example Request:**
```bash
curl -H "Accept: application/json" \
     "http://your-domain.com/api/events/?kind=LOAD_PICKUP"
```

**Example Response:**
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "title": "Load 1 Pickup",
      "display_title": "Load 1 Pickup",
      "start_dt": "2025-01-15T09:00:00Z",
      "end_dt": null,
      "all_day": true,
      "kind": "LOAD_PICKUP",
      "status": "CONFIRMED",
      "truckload": {
        "id": 1,
        "year": 2025,
        "load_number": 1,
        "pickup_date": "2025-01-15",
        "received_date": null,
        "notes": "",
        "shed_count": 1
      },
      "notes": "",
      "created_by": null,
      "updated_by": null,
      "created_at": "2025-01-15T10:00:00Z",
      "updated_at": "2025-01-15T10:00:00Z"
    }
  ]
}
```

---

### 4. Lead Times

**Endpoint:** `/api/leadtimes/`

**Methods:** GET, HEAD, OPTIONS

**Authentication:** Optional (Read-only access without authentication)

**Description:** Lists vendor lead times for ordering.

**Filtering:**
- `?vendor=COULAN` - Filter by vendor (COULAN, BERGAR, LANSTR, etc.)
- `?product_line=Gable Sheds` - Filter by product line
- `?leadtime_units=wks` - Filter by time units (days, wks, months)

**Example Request:**
```bash
curl -H "Accept: application/json" http://your-domain.com/api/leadtimes/
```

**Example Response:**
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "vendor": "COULAN",
      "product_line": "Gable Sheds",
      "leadtime_units": "wks",
      "lead_time": "8"
    }
  ]
}
```

---

### 5. Cash Audits (Protected)

**Endpoint:** `/api/cashaudits/`

**Methods:** GET, HEAD, OPTIONS

**Authentication:** **REQUIRED** (Token or Session)

**Description:** Lists cash audit records. This endpoint requires authentication due to sensitive financial data.

**Example Request:**
```bash
curl -H "Authorization: Token your-auth-token-here" \
     -H "Accept: application/json" \
     http://your-domain.com/api/cashaudits/
```

**Example Response:**
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "created_at": "2025-01-15T14:30:00Z",
      "user": {
        "id": 1,
        "username": "admin",
        "first_name": "Admin",
        "last_name": "User"
      },
      "counts": {"$1": 10, "$5": 5, "$10": 3},
      "subtotals": {"$1": 10, "$5": 25, "$10": 30},
      "total": "65.00",
      "ebms_balance": "70.00",
      "difference": "-5.00",
      "notes": ""
    }
  ]
}
```

---

### 6. Serial Aliases

**Endpoint:** `/api/serialaliases/`

**Methods:** GET, HEAD, OPTIONS

**Authentication:** Optional (Read-only access without authentication)

**Description:** Maps photo-embedded serial numbers to actual serial numbers for shed photo reuse.

**Example Request:**
```bash
curl -H "Accept: application/json" http://your-domain.com/api/serialaliases/
```

**Example Response:**
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 1,
      "photo_serial": "OLD-123",
      "actual_serial": "NEW-456",
      "created_at": "2025-01-15T10:00:00Z"
    }
  ]
}
```

---

## Pagination

All list endpoints support pagination with a default page size of 50 items.

**Navigate pages:**
```bash
# First page (default)
curl -H "Accept: application/json" http://your-domain.com/api/sheds/

# Second page
curl -H "Accept: application/json" http://your-domain.com/api/sheds/?page=2
```

**Response format:**
```json
{
  "count": 150,
  "next": "http://your-domain.com/api/sheds/?page=2",
  "previous": null,
  "results": [...]
}
```

---

## Common Response Codes

- **200 OK** - Request successful
- **401 Unauthorized** - Authentication required or invalid
- **403 Forbidden** - Authenticated but lacking permission
- **404 Not Found** - Resource not found
- **500 Internal Server Error** - Server error

---

## Browsable API

The API includes a browsable web interface when accessed through a browser. Simply navigate to any endpoint in your browser while logged in to explore the API interactively.

Example: `http://your-domain.com/api/`

---

## Rate Limiting

Currently, there is no rate limiting configured. This may be added in future versions.

---

## Data Access Policy

### Public (No Authentication Required)
- **Inventory** (TruckLoad, Shed) - Read-only access
- **Schedule** (CalendarEvent) - Read-only access
- **Lead Times** - Read-only access
- **Serial Aliases** - Read-only access

### Authentication Required
- **Cash Audits** - Contains sensitive financial data
- **Write Operations** - All modifications require authentication (currently not enabled)

### Excluded from API
- User passwords and authentication credentials
- Admin-only data
- System configuration

---

## Integration Examples

### Python Example

```python
import requests

# Get authentication token
response = requests.post(
    'http://your-domain.com/api/auth/token/',
    json={'username': 'your_username', 'password': 'your_password'}
)
token = response.json()['token']

# Use token for authenticated requests
headers = {
    'Authorization': f'Token {token}',
    'Accept': 'application/json'
}

# Get all sheds
sheds = requests.get('http://your-domain.com/api/sheds/', headers=headers)
print(sheds.json())

# Filter sheds by status
available_sheds = requests.get(
    'http://your-domain.com/api/sheds/?status=inv',
    headers=headers
)
print(available_sheds.json())
```

### JavaScript Example

```javascript
// Get authentication token
async function getToken(username, password) {
  const response = await fetch('http://your-domain.com/api/auth/token/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ username, password }),
  });
  const data = await response.json();
  return data.token;
}

// Get sheds
async function getSheds(token) {
  const response = await fetch('http://your-domain.com/api/sheds/', {
    headers: {
      'Authorization': `Token ${token}`,
      'Accept': 'application/json',
    },
  });
  return await response.json();
}

// Usage
const token = await getToken('your_username', 'your_password');
const sheds = await getSheds(token);
console.log(sheds);
```

---

## Support

For API issues or feature requests, please contact the development team or create an issue in the repository.
