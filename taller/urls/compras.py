"""Rutas de compras: URL -> controlador (taller/views/compras.py)."""
from django.urls import path

from ..views import compras as v

urlpatterns = [
    path("", v.CompraList.as_view(), name="compra_list"),
    path("nueva/", v.CompraCreate.as_view(), name="compra_create"),
    path("<int:pk>/editar/", v.CompraUpdate.as_view(), name="compra_update"),
    path("<int:pk>/anular/", v.CompraAnular.as_view(), name="compra_anular"),
]
