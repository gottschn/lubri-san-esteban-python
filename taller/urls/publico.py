"""Rutas de publico: URL -> controlador (taller/views/publico.py)."""
from django.urls import path

from ..views import publico as v

# Link de solo lectura que se manda al cliente por WhatsApp (firmado, sin login).
urlpatterns = [
    path("<str:token>/", v.EstadoCuentaPublico.as_view(), name="estado_publico"),
]
