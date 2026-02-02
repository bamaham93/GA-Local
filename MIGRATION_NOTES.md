# Migration Notes

## 2026-01-26: High-traffic index additions
- Added indexes on `inventory.TruckLoad` for `pickup_date` and `received_date`.
- Added composite indexes on `inventory.Shed` for `(status, pickup_date)`, `(status, load)`, and `(status, door_location)`.
- Related migration: `inventory.0034_add_high_traffic_indexes`.
