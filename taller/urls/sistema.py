"""Rutas del sistema (copias de seguridad): URL -> controlador (taller/views/sistema.py)."""
from django.urls import path

from ..views import sistema as v

urlpatterns = [
    path("copias/", v.CopiasView.as_view(), name="copias"),
    path("copias/hacer/", v.HacerCopiaView.as_view(), name="copia_hacer"),
    path("copias/carpeta-extra/", v.CarpetaExtraView.as_view(), name="copia_carpeta_extra"),
    path("copias/<str:nombre>/volver/", v.RestaurarCopiaView.as_view(), name="copia_restaurar"),
    path("copias/<str:nombre>/", v.DescargarCopiaView.as_view(), name="copia_descargar"),
]
