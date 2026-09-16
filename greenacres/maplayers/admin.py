import json

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from . import geojson_io
from .forms import GeoJSONImportForm
from .models import MapFeature, MapLayer


@admin.register(MapLayer)
class MapLayerAdmin(admin.ModelAdmin):
    change_list_template = "admin/maplayers/maplayer/change_list.html"
    list_display = (
        "name",
        "color_swatch",
        "feature_count",
        "is_active",
        "default_visible",
        "imported_at",
    )
    list_filter = ("is_active", "default_visible")
    search_fields = ("name", "description")
    actions = ["export_as_geojson"]

    @admin.display(description="Color")
    def color_swatch(self, obj):
        return format_html(
            '<span style="display:inline-block;width:1rem;height:1rem;border-radius:3px;'
            'border:1px solid #0003;background:{}" title="{}"></span>',
            obj.color,
            obj.color,
        )

    @admin.display(description="Features")
    def feature_count(self, obj):
        return obj.features.count()

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "import-geojson/",
                self.admin_site.admin_view(self.import_geojson_view),
                name="maplayers_maplayer_import_geojson",
            ),
        ]
        return custom + urls

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        if self.has_import_permission(request):
            extra_context["import_geojson_url"] = reverse(
                "admin:maplayers_maplayer_import_geojson"
            )
        return super().changelist_view(request, extra_context=extra_context)

    def has_import_permission(self, request):
        return self.has_add_permission(request)

    def import_geojson_view(self, request):
        if not self.has_import_permission(request):
            raise PermissionDenied

        changelist_url = reverse("admin:maplayers_maplayer_changelist")
        form = GeoJSONImportForm(request.POST or None, request.FILES or None)

        if request.method == "POST" and form.is_valid():
            try:
                parsed_features = geojson_io.parse_geojson(form.cleaned_data["geojson_file"])
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                target_layer = form.cleaned_data["target_layer"]
                if target_layer:
                    layer = target_layer
                else:
                    layer = MapLayer.objects.create(
                        name=form.cleaned_data["new_layer_name"],
                        description=form.cleaned_data["description"],
                        color=form.cleaned_data["color"] or "#2563eb",
                    )
                layer.source_filename = form.cleaned_data["geojson_file"].name
                layer.imported_at = timezone.now()
                layer.save(update_fields=["source_filename", "imported_at"])
                geojson_io.save_import(layer, parsed_features)
                messages.success(
                    request,
                    f'Imported {len(parsed_features)} feature(s) into "{layer.name}".',
                )
                return redirect(changelist_url)

        context = {
            **self.admin_site.each_context(request),
            "title": "Import GeoJSON",
            "opts": self.model._meta,
            "changelist_url": changelist_url,
            "form": form,
        }
        return render(request, "admin/maplayers/maplayer/import_geojson.html", context)

    @admin.action(description="Export selected layers as GeoJSON")
    def export_as_geojson(self, request, queryset):
        layers = list(queryset)
        if not layers:
            return None

        if len(layers) == 1:
            layer = layers[0]
            feature_collection = geojson_io.build_feature_collection(layer.features.all())
            filename = f"{layer.name}.geojson"
        else:
            features = MapFeature.objects.filter(layer__in=layers).select_related("layer")
            feature_collection = geojson_io.build_feature_collection(features, stamp_layer=True)
            filename = f"maplayers-export-{timezone.now().date().isoformat()}.geojson"

        response = HttpResponse(
            json.dumps(feature_collection, indent=2),
            content_type="application/geo+json",
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


@admin.register(MapFeature)
class MapFeatureAdmin(admin.ModelAdmin):
    list_display = ("label", "layer", "geometry_type", "id")
    list_filter = ("layer",)
    search_fields = ("label",)
    autocomplete_fields = ["layer"]
