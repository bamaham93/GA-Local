"""Signal handlers for pallet estimation."""

from __future__ import annotations

import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


def parse_and_estimate_pallets(extra_load_item):
    """Parse PO notes and store pallet estimate records for furniture items."""
    from .models import ExtraLoadItem, PalletEstimate, POLineItem
    from .pallet_engine import PalletPacker, POLineItemParser

    if extra_load_item.category != ExtraLoadItem.Category.FURNITURE:
        extra_load_item.po_line_items.all().delete()
        PalletEstimate.objects.filter(extra_load_item=extra_load_item).delete()
        return

    parsed_items = POLineItemParser.parse_notes_field(
        extra_load_item.imported_text or extra_load_item.notes
    )
    if not parsed_items:
        extra_load_item.po_line_items.all().delete()
        PalletEstimate.objects.filter(extra_load_item=extra_load_item).delete()
        return

    extra_load_item.po_line_items.all().delete()
    for item in parsed_items:
        POLineItem.objects.create(
            extra_load_item=extra_load_item,
            sku=item["sku"],
            quantity=item["quantity"],
            vendor=item["vendor"],
            description=item["description"],
        )

    sim_results = PalletPacker().simulate_with_variance(parsed_items, num_runs=20)
    if not sim_results["results"]:
        return

    variance_ratio = (sim_results["max"] - sim_results["min"]) / max(
        1, sim_results["center"]
    )
    confidence = max(1, min(100, int(100 * (1 - min(1, variance_ratio)))))

    PalletEstimate.objects.update_or_create(
        extra_load_item=extra_load_item,
        defaults={
            "center_estimate": sim_results["center"],
            "low_bound": sim_results["low"],
            "high_bound": sim_results["high"],
            "outlier_min": sim_results["min"],
            "outlier_max": sim_results["max"],
            "simulation_data": sim_results["results"],
            "confidence": confidence,
        },
    )

    logger.info(
        "Estimated %s pallets for ExtraLoadItem %s",
        sim_results["center"],
        extra_load_item.pk,
    )


@receiver(post_save, sender="inventory.ExtraLoadItem")
def on_extra_load_item_saved(sender, instance, **kwargs):
    if kwargs.get("raw"):
        return
    fields = kwargs.get("update_fields")
    if fields is not None and not {"category", "notes", "imported_text"}.intersection(
        fields
    ):
        return
    try:
        parse_and_estimate_pallets(instance)
    except Exception:
        logger.exception("Pallet estimation failed for ExtraLoadItem %s", instance.pk)
