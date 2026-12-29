"""
URL configuration for greenacres project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from api.pwa_views import manifest_view, service_worker_view
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from inventory import views

from greenacres.designer import color_catalog, designer, submit_design
from greenacres.designer_report import design_report
from greenacres.designer_sheet import design_sheet

urlpatterns = [
    path("designer/", designer, name="shed-designer"),
    path("designer/colors/", color_catalog, name="designer-colors"),
    path("designer/submit/", submit_design, name="designer-submit"),
    path("designer/report/", design_report, name="designer-report"),
    path("designer/sheet/", design_sheet, name="designer-sheet"),
    path("", views.home, name="home"),
    # PWA endpoints — served at root level so the service worker scope is "/"
    path("sw.js", service_worker_view, name="service-worker"),
    path("manifest.webmanifest", manifest_view, name="pwa-manifest"),
    path(
        "offline/",
        TemplateView.as_view(template_name="offline.html"),
        name="offline",
    ),
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    path("api/", include("api.urls")),
    path("reports/", include("reports.urls")),
    path("leadtime/", include("leadtime.urls")),
    path("accounts/", include("accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
    path("accounts/", include("allauth.urls")),
    path("inventory/", include("inventory.urls")),
    path("conditions/", include("conditions.urls")),
    path("webtools/", include("webtools.urls")),
    path("delivery/", include("delivery.urls")),
    path("todo/", include("todo.urls")),
    path("reference/", include("reference.urls")),
    path("reports/", include("reports.urls")),
    path("schedule/", include("schedule.urls")),
    path("notifications/", include("notifications.urls")),
    path("pos/", include("pos.urls")),
    path("management/", include("stores.urls")),
    path("management/maintenance/", include("maintenance.urls")),
    path("lot/", include("lot.urls")),
    path("maplayers/", include("maplayers.urls")),
    path("wiki/_notify/", include("django_nyt.urls")),
    path("wiki/", include("wiki.urls")),
]
