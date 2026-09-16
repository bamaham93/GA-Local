from django.contrib.auth.decorators import login_required
from django.http import JsonResponse

from . import geojson_io
from .models import MapLayer


@login_required
def active_layers(request):
    layers = MapLayer.objects.filter(is_active=True).prefetch_related("features")
    return JsonResponse(
        {
            "layers": [
                {
                    "id": layer.id,
                    "name": layer.name,
                    "color": layer.color,
                    "default_visible": layer.default_visible,
                    "geojson": geojson_io.build_feature_collection(layer.features.all()),
                }
                for layer in layers
            ]
        }
    )
