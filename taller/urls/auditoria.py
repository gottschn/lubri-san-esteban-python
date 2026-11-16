"""Rutas de auditoria: URL -> controlador (taller/views/auditoria.py)."""
from django.urls import path

from ..views import auditoria as v

urlpatterns = [
    path("", v.AuditoriaList.as_view(), name="auditoria_list"),
]
