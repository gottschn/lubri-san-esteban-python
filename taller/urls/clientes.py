"""Rutas de clientes: URL -> controlador (taller/views/clientes.py)."""
from django.urls import path

from ..views import clientes as v

urlpatterns = [
    path("", v.ClienteList.as_view(), name="cliente_list"),
    path("nuevo/", v.ClienteCreate.as_view(), name="cliente_create"),
    path("<int:pk>/", v.ClienteDetalle.as_view(), name="cliente_detalle"),
    path("<int:pk>/editar/", v.ClienteUpdate.as_view(), name="cliente_update"),
    path("<int:pk>/baja/", v.ClienteBaja.as_view(), name="cliente_baja"),
    path("<int:pk>/reactivar/", v.ClienteReactivar.as_view(), name="cliente_reactivar"),
]
