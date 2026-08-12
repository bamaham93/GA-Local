"""
Test that database indexes are properly configured on the Shed model.
"""
from django.test import TestCase
from inventory.models import Shed, TruckLoad


class ShedIndexTest(TestCase):
    """Test that the Shed model has appropriate database indexes."""

    def test_shed_has_meta_indexes(self):
        """Test that the Shed model has Meta.indexes defined."""
        self.assertTrue(hasattr(Shed, "_meta"))
        meta = Shed._meta
        self.assertTrue(hasattr(meta, "indexes"))
        self.assertIsNotNone(meta.indexes)

    def test_shed_has_expected_indexes(self):
        """Test that specific indexes are defined in Meta.indexes."""
        meta = Shed._meta
        indexes = meta.indexes

        # Check that we have the expected number of composite indexes
        self.assertEqual(len(indexes), 9, "Expected 9 indexes in Meta.indexes")

        # Convert indexes to a set of field tuples for easier checking
        index_fields = [tuple(idx.fields) for idx in indexes]

        # Check for specific composite indexes
        self.assertIn(("status", "serial"), index_fields,
                      "Missing composite index on (status, serial)")
        self.assertIn(("status", "pickup_date"), index_fields,
                      "Missing composite index on (status, pickup_date)")
        self.assertIn(("status", "load"), index_fields,
                      "Missing composite index on (status, load)")
        self.assertIn(("status", "door_location"), index_fields,
                      "Missing composite index on (status, door_location)")
        self.assertIn(("customer_code",), index_fields,
                      "Missing index on customer_code")
        self.assertIn(("load",), index_fields,
                      "Missing index on load")
        self.assertIn(("roofing_color",), index_fields,
                      "Missing index on roofing_color")
        self.assertIn(("pickup_date",), index_fields,
                      "Missing index on pickup_date")
        self.assertIn(("order_date",), index_fields,
                      "Missing index on order_date")

    def test_shed_has_field_level_indexes(self):
        """Test that individual fields have db_index=True where expected."""
        meta = Shed._meta

        # Fields that should have db_index=True
        indexed_fields = {
            "serial": True,
            "customer_code": True,
            "width": True,
            "length": True,
            "style": True,
            "siding_color": True,
            "trim_color": True,
            "roofing_color": True,
            "door_location": True,
            "status": True,
        }

        for field_name, should_be_indexed in indexed_fields.items():
            field = meta.get_field(field_name)
            self.assertEqual(
                field.db_index,
                should_be_indexed,
                f"Field {field_name} db_index should be {should_be_indexed}"
            )

    def test_composite_index_for_common_query_pattern(self):
        """Test that the (status, serial) composite index exists for order_by queries."""
        meta = Shed._meta
        indexes = meta.indexes
        
        # Find the composite index
        status_serial_index = None
        for idx in indexes:
            if idx.fields == ["status", "serial"]:
                status_serial_index = idx
                break
        
        self.assertIsNotNone(
            status_serial_index,
            "Composite index on (status, serial) not found"
        )


class TruckLoadIndexTest(TestCase):
    """Test that the TruckLoad model has appropriate database indexes."""

    def test_truckload_has_expected_indexes(self):
        meta = TruckLoad._meta
        indexes = meta.indexes

        self.assertEqual(len(indexes), 3, "Expected 3 indexes in Meta.indexes")

        index_fields = [tuple(idx.fields) for idx in indexes]
        self.assertIn(("order_date",), index_fields,
                      "Missing index on order_date")
        self.assertIn(("pickup_date",), index_fields,
                      "Missing index on pickup_date")
        self.assertIn(("received_date",), index_fields,
                      "Missing index on received_date")
