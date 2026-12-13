"""
URL configuration for Bitcoin Futures Trading Adviser.
"""

from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("adviser.urls")),
]
