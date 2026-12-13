from django.urls import path
from . import views

app_name = "adviser"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api/refresh/", views.api_refresh, name="api_refresh"),
    path("signal/save/", views.save_signal, name="save_signal"),
]
