"""Rutas de panel: URL -> controlador (taller/views/panel.py)."""
from django.urls import path

from ..views import panel as v

urlpatterns = [
    path("", v.InicioView.as_view(), name="inicio"),
]
