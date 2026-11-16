"""Rutas de reportes: URL -> controlador (taller/views/reportes.py)."""
from django.urls import path

from ..views import reportes as v

urlpatterns = [
    path("", v.ReportesView.as_view(), name="reportes"),
]
