"""Calculations used by the internal site-prep pricing review."""

from decimal import Decimal, ROUND_CEILING


TEN_DOLLARS = Decimal("10.00")
CUBIC_FEET_PER_CUBIC_YARD_AT_ONE_INCH = Decimal("324.00")
MIN_TONS_PER_CUBIC_YARD = Decimal("1.40")
MAX_TONS_PER_CUBIC_YARD = Decimal("1.50")


def calculate_site_prep_price(site_prep_type, width_ft, length_ft, surcharge=Decimal("0.00")):
    """Return all price and material inputs for a site-prep size.

    The customer price is rounded once, after the ZIP surcharge is added.
    """
    width = Decimal(str(width_ft))
    length = Decimal(str(length_ft))
    surcharge = Decimal(surcharge or 0)
    area = width * length
    local_price = Decimal(site_prep_type.base_price) + (
        Decimal(site_prep_type.price_per_square_foot) * area
    )
    price_before_rounding = local_price + surcharge
    final_price = (
        (price_before_rounding / TEN_DOLLARS).to_integral_value(rounding=ROUND_CEILING)
        * TEN_DOLLARS
    )
    cubic_yards = (
        area * Decimal(site_prep_type.material_depth_inches)
    ) / CUBIC_FEET_PER_CUBIC_YARD_AT_ONE_INCH
    minimum_tons = cubic_yards * MIN_TONS_PER_CUBIC_YARD
    maximum_tons = cubic_yards * MAX_TONS_PER_CUBIC_YARD
    material_price_per_ton = Decimal(site_prep_type.material_price_per_ton)
    minimum_material_cost = minimum_tons * material_price_per_ton
    maximum_material_cost = maximum_tons * material_price_per_ton

    return {
        "width": width,
        "length": length,
        "area": area,
        "base_price": Decimal(site_prep_type.base_price),
        "price_per_square_foot": Decimal(site_prep_type.price_per_square_foot),
        "local_price": local_price,
        "surcharge": surcharge,
        "price_before_rounding": price_before_rounding,
        "final_price": final_price,
        "material_depth_inches": Decimal(site_prep_type.material_depth_inches),
        "material_price_per_ton": material_price_per_ton,
        "cubic_yards": cubic_yards.quantize(Decimal("0.01")),
        "minimum_tons": minimum_tons.quantize(Decimal("0.01")),
        "maximum_tons": maximum_tons.quantize(Decimal("0.01")),
        "minimum_material_cost": minimum_material_cost.quantize(Decimal("0.01")),
        "maximum_material_cost": maximum_material_cost.quantize(Decimal("0.01")),
    }

