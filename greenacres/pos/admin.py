import csv
import io

from django.contrib import admin, messages
from django.shortcuts import redirect, render
from django.urls import path

from .models import DeliveryPriceGroup, ZipDeliveryRate


def _parse_price(raw):
    """Convert '$97.00' or 'N/A' or '' to a Decimal-compatible string or None."""
    value = raw.strip().lstrip("$").replace(",", "")
    if not value or value.upper() == "N/A":
        return None
    return value


class CsvImportForm:
    """Minimal form wrapper — we validate in the view."""


class ZipDeliveryRateInline(admin.TabularInline):
    """A group owns its ZIP rows, so a ZIP can only appear once."""

    model = ZipDeliveryRate
    extra = 0
    fields = ["zip_code"]
    ordering = ["zip_code"]


@admin.register(DeliveryPriceGroup)
class DeliveryPriceGroupAdmin(admin.ModelAdmin):
    """Table-first price management: one row per shared delivery matrix."""

    list_display = ["name", "zip_count", "zip_codes"] + [
        field for _, field in DeliveryPriceGroup.price_fields()
    ]
    search_fields = ["name"]
    inlines = [ZipDeliveryRateInline]

    @admin.display(description="ZIPs")
    def zip_count(self, obj):
        return obj.zip_delivery_rates.count()

    @admin.display(description="Assigned ZIP codes")
    def zip_codes(self, obj):
        return ", ".join(
            obj.zip_delivery_rates.order_by("zip_code").values_list("zip_code", flat=True)
        )


@admin.register(ZipDeliveryRate)
class ZipDeliveryRateAdmin(admin.ModelAdmin):
    """The single ZIP table; pricing is inherited from the selected group."""

    list_display = ["zip_code", "delivery_price_group"]
    list_filter = ["delivery_price_group"]
    search_fields = ["zip_code", "delivery_price_group__name"]
    ordering = ["zip_code"]
    autocomplete_fields = ["delivery_price_group"]

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "import-csv/",
                self.admin_site.admin_view(self.import_csv_view),
                name="pos_zipdeliveryrate_import_csv",
            ),
        ]
        return custom + urls

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context["import_csv_url"] = "import-csv/"
        return super().changelist_view(request, extra_context=extra_context)

    def import_csv_view(self, request):
        if request.method == "POST":
            csv_file = request.FILES.get("csv_file")
            if not csv_file:
                self.message_user(request, "No file was uploaded.", level=messages.ERROR)
                return redirect(".")

            try:
                text = csv_file.read().decode("utf-8-sig")
            except UnicodeDecodeError:
                self.message_user(
                    request, "Could not decode file — please upload a UTF-8 CSV.", level=messages.ERROR
                )
                return redirect(".")

            reader = csv.DictReader(io.StringIO(text))
            field_map = {
                label: field
                for label, field in DeliveryPriceGroup.CSV_COLUMN_MAP
                if field
            }
            field_map["Pavillion Delivery"] = "pavilion"

            created = updated = skipped = 0
            errors = []

            for i, row in enumerate(reader, start=2):
                zip_val = row.get("ZIP", "").strip()
                if not zip_val:
                    skipped += 1
                    continue

                defaults = {}
                for header, field_name in field_map.items():
                    raw = row.get(header, "")
                    defaults[field_name] = _parse_price(raw)

                try:
                    price_group = DeliveryPriceGroup.objects.filter(**defaults).first()
                    if price_group is None:
                        price_group = DeliveryPriceGroup.objects.create(
                            name=self._next_group_name(), **defaults
                        )
                    _, was_created = ZipDeliveryRate.objects.update_or_create(
                        zip_code=zip_val,
                        defaults={"delivery_price_group": price_group},
                    )
                    if was_created:
                        created += 1
                    else:
                        updated += 1
                except Exception as exc:
                    errors.append(f"Row {i} (ZIP {zip_val}): {exc}")

            if errors:
                for err in errors[:10]:
                    self.message_user(request, err, level=messages.WARNING)

            self.message_user(
                request,
                f"Import complete — {created} created, {updated} updated, {skipped} skipped.",
                level=messages.SUCCESS,
            )
            return redirect("..")

        context = {
            **self.admin_site.each_context(request),
            "title": "Import ZIP Delivery Rates from CSV",
            "opts": self.model._meta,
        }
        return render(request, "admin/pos/zipdeliveryrate/import_csv.html", context)

    @staticmethod
    def _next_group_name():
        """Choose the next readable name for a delivery matrix from a CSV."""
        number = 1
        while DeliveryPriceGroup.objects.filter(name=f"Group {number}").exists():
            number += 1
        return f"Group {number}"
