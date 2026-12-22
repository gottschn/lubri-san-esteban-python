"""Rutas de "A cobrar": URL -> controlador (taller/views/cobranzas.py)."""
from django.urls import path

from ..views import cobranzas as v

urlpatterns = [
    path("", v.ACobrarView.as_view(), name="a_cobrar"),
    path("<int:pk>/recordar/", v.RecordarView.as_view(), name="recordar"),
]
