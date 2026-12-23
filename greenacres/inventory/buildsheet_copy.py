"""Make an independent copy of a whole buildsheet layout, in either format."""

import copy
import os

from django.db import transaction

from .models import BuildsheetLayout, BuildsheetLayoutAuditLog

NAME_LIMIT = BuildsheetLayout._meta.get_field("name").max_length
FILE_FIELDS = ("background_image", "background_pdf")


class CopyError(Exception):
    """A problem the person copying a layout can be told about."""


def suggested_name(source):
    return f"Copy of {source.name}"[:NAME_LIMIT]


def copy_layout(source_pk, name, description, user):
    """Create the copy, or raise CopyError and leave nothing behind."""
    name = name.strip()
    if not name:
        raise CopyError("Enter a name for the copy.")
    if len(name) > NAME_LIMIT:
        raise CopyError(f"Names can be at most {NAME_LIMIT} characters.")

    saved_files = []
    try:
        with transaction.atomic():
            # The row lock makes a double submit wait, then see the first copy.
            source = BuildsheetLayout.objects.select_for_update().get(pk=source_pk)
            if BuildsheetLayout.objects.filter(name__iexact=name).exists():
                raise CopyError(f"A layout named '{name}' already exists.")
            duplicate = BuildsheetLayout(
                name=name,
                description=description,
                layout_data=copy.deepcopy(source.layout_data),
                is_default=False,
                created_by=user,
            )
            for field_name in FILE_FIELDS:
                original = getattr(source, field_name)
                if not original:
                    continue
                # A separate file, so neither layout depends on the other's.
                target = getattr(duplicate, field_name)
                with original.open("rb") as content:
                    target.save(os.path.basename(original.name), content, save=False)
                saved_files.append(target)
            duplicate.save()
            BuildsheetLayoutAuditLog.objects.create(
                layout=duplicate,
                layout_name=duplicate.name,
                changed_by=user,
                action=BuildsheetLayoutAuditLog.Action.CREATE,
                previous_data={},
                new_data=duplicate.layout_data,
                note=f"Copied from layout '{source.name}' (#{source.pk}).",
            )
    except BaseException as error:
        for saved in saved_files:
            saved.storage.delete(saved.name)
        if isinstance(error, OSError):
            raise CopyError(
                "The background file could not be copied. Nothing was created."
            ) from error
        raise
    return duplicate
