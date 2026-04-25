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

from django.contrib import admin
from django.urls import include, path
from inventory import views

urlpatterns = [
    path("", views.home, name="home"),
    path("admin/", admin.site.urls),
    path("api/", include("api.urls")),
    path("reports/", include("reports.urls")),
    path("leadtime/", include("leadtime.urls")),
    path("accounts/", include("accounts.urls")),
    path("accounts/", include("django.contrib.auth.urls")),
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
]
