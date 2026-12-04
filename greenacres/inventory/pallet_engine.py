"""Pallet bin-packing estimation for furniture PO notes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from statistics import median
from typing import Iterable


@dataclass(frozen=True)
class BoxSpec:
    length: float
    width: float
    height: float

    def volume(self) -> float:
        return self.length * self.width * self.height

    def scaled(self, multiplier: float) -> "BoxSpec":
        return BoxSpec(
            length=max(1, self.length * multiplier),
            width=max(1, self.width * multiplier),
            height=max(1, self.height * multiplier),
        )


class PalletConfig:
    PALLET_LENGTH = 48
    PALLET_WIDTH = 40
    MAX_HEIGHT = 60


class VendorBoxMap:
    """Maps vendors to typical furniture carton dimensions."""

    DEFAULT_BOX = BoxSpec(length=28, width=24, height=12)

    VENDOR_DEFAULTS = {
        "BERGAR": BoxSpec(length=28, width=24, height=12),
        "ECWOOD": BoxSpec(length=28, width=24, height=12),
        "WINVAL": BoxSpec(length=28, width=24, height=12),
        "BEADAMOUT": BoxSpec(length=24, width=20, height=10),
    }

    @classmethod
    def get_box(cls, vendor: str = "", dimension_multiplier: float = 1.0) -> BoxSpec:
        vendor_key = (vendor or "").strip().upper()
        box = cls.VENDOR_DEFAULTS.get(vendor_key, cls.DEFAULT_BOX)
        return box.scaled(dimension_multiplier)


class POLineItemParser:
    """Parses SKU, quantity, vendor, and description from PO notes."""

    ITEM_SPLIT_RE = re.compile(r"^\s*\d+\.\s+", flags=re.MULTILINE)
    QTY_RE = re.compile(r"\bQty:\s*([\d.]+)", flags=re.IGNORECASE)
    SKU_RE = re.compile(
        r"\bProduct\s+Code:\s*([A-Z0-9][A-Z0-9._/-]*)", flags=re.IGNORECASE
    )
    VENDOR_RE = re.compile(r"\bVendor:\s*([^;\n]+)", flags=re.IGNORECASE)
    DESC_RE = re.compile(r"\bDescription:\s*([^;\n]+)", flags=re.IGNORECASE)

    @classmethod
    def parse_notes_field(cls, notes: str | None) -> list[dict[str, object]]:
        if not notes:
            return []

        parsed = []
        items_raw = cls.ITEM_SPLIT_RE.split(notes)

        for item in items_raw:
            item = item.strip()
            if not item:
                continue

            qty_match = cls.QTY_RE.search(item)
            sku_match = cls.SKU_RE.search(item)
            if not qty_match or not sku_match:
                continue

            quantity = int(float(qty_match.group(1)))
            if quantity <= 0:
                continue

            vendor_match = cls.VENDOR_RE.search(item)
            desc_match = cls.DESC_RE.search(item)
            parsed.append(
                {
                    "sku": sku_match.group(1).strip().upper(),
                    "quantity": quantity,
                    "vendor": vendor_match.group(1).strip() if vendor_match else "",
                    "description": desc_match.group(1).strip() if desc_match else "",
                }
            )

        return parsed


class Pallet:
    """A simple stacked pallet with one active height total."""

    def __init__(self, config: PalletConfig | None = None):
        self.config = config or PalletConfig()
        self.current_height = 0.0

    def try_add_box(self, box: BoxSpec) -> bool:
        if box.length > self.config.PALLET_LENGTH or box.width > self.config.PALLET_WIDTH:
            return False
        if self.current_height + box.height > self.config.MAX_HEIGHT:
            return False

        self.current_height += box.height
        return True


class PalletPacker:
    """Simulates first-fit decreasing packing onto pallets."""

    VARIANCE_MULTIPLIERS = (
        0.9,
        0.95,
        1.0,
        1.05,
        1.1,
        0.92,
        0.98,
        1.02,
        1.08,
        1.12,
    )

    def pack_order(
        self, line_items: Iterable[dict[str, object]], dimension_multiplier: float = 1.0
    ) -> int:
        boxes = []
        for item in line_items:
            quantity = int(item["quantity"])
            box = VendorBoxMap.get_box(
                str(item.get("vendor", "")),
                dimension_multiplier=dimension_multiplier,
            )
            boxes.extend(box for _ in range(quantity))

        if not boxes:
            return 0

        boxes.sort(key=lambda box: box.volume(), reverse=True)

        pallets: list[Pallet] = []
        for box in boxes:
            for pallet in pallets:
                if pallet.try_add_box(box):
                    break
            else:
                pallet = Pallet()
                pallet.try_add_box(box)
                pallets.append(pallet)

        return len(pallets)

    def simulate_with_variance(
        self, line_items: list[dict[str, object]], num_runs: int = 20
    ) -> dict[str, object]:
        if not line_items or num_runs <= 0:
            return {"results": [], "center": 0, "low": 0, "high": 0, "min": 0, "max": 0}

        results = [
            self.pack_order(
                line_items,
                dimension_multiplier=self.VARIANCE_MULTIPLIERS[
                    index % len(self.VARIANCE_MULTIPLIERS)
                ],
            )
            for index in range(num_runs)
        ]
        sorted_results = sorted(results)

        return {
            "results": results,
            "center": int(median(sorted_results)),
            "low": self._percentile(sorted_results, 25),
            "high": self._percentile(sorted_results, 75),
            "min": min(sorted_results),
            "max": max(sorted_results),
        }

    @staticmethod
    def _percentile(sorted_values: list[int], percentile: int) -> int:
        if not sorted_values:
            return 0
        index = round((len(sorted_values) - 1) * (percentile / 100))
        return sorted_values[index]
