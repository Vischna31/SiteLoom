from django.contrib import admin
from django.urls import include, path

from cabinet.api import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", api.urls),
    path("", include("cabinet.urls")),
]
