"""Rutas de productos: URL -> controlador (taller/views/productos.py)."""
from django.urls import path

from ..views import productos as v

urlpatterns = [
    path("", v.ProductoList.as_view(), name="producto_list"),
    path("nuevo/", v.ProductoCreate.as_view(), name="producto_create"),
    path("<int:pk>/editar/", v.ProductoUpdate.as_view(), name="producto_update"),
    path("<int:pk>/baja/", v.ProductoBaja.as_view(), name="producto_baja"),
    path("<int:pk>/reactivar/", v.ProductoReactivar.as_view(), name="producto_reactivar"),
    path("<int:pk>/movimientos/", v.ProductoMovimientos.as_view(), name="producto_movimientos"),
]
