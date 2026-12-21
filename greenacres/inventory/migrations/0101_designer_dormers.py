"""Add missing dormer products without replacing a store's catalog data."""

import logging

from django.db import migrations
from django.db.models import Q

logger = logging.getLogger(__name__)

# Frozen migration data. Do not import the current Designer mapping here.
PRODUCTS = (
    ("dormer_country", "SOCD", ("Country Dormer",)),
    ("dormer_transom", "SOTD", ("Transom Dormer", "Shed Dormer")),
    ("dormer_frontier", "SOFD", ("Frontier Dormer",)),
    (
        "dormer_country_doors",
        "SOCDD",
        (
            "Country Dormer with Doors",
            "Country Dormer with Door",
            "Country Dormer with a Door",
        ),
    ),
    ("dormer_reverse_gable", "SOD", ("Reverse Gable Dormer",)),
)


def add_missing_dormers(apps, schema_editor):
    options = apps.get_model("inventory", "ShedOption").objects.using(
        schema_editor.connection.alias
    )
    for key, code, names in PRODUCTS:
        match = Q(designer_mapping=key)
        match |= Q(code__iexact=code)
        for name in names:
            match |= Q(name__iexact=name)
        candidates = list(options.filter(match))
        if not candidates:
            options.create(name=names[0], code=code, designer_mapping=key)
            continue
        if len(candidates) != 1:
            logger.warning("Review duplicate products for %s. No changes made.", key)
            continue
        product = candidates[0]
        if product.designer_mapping not in ("", key) or (
            product.code and product.code.strip().upper() != code
        ):
            logger.warning(
                "Review conflicting catalog entry for %s. No changes made.", key
            )
            continue
        if not product.code:
            options.filter(pk=product.pk).update(code=code)


class Migration(migrations.Migration):
    dependencies = [("inventory", "0100_designer_lengths")]
    operations = [migrations.RunPython(add_missing_dormers, migrations.RunPython.noop)]
