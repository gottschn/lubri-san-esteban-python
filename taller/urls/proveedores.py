"""Rutas de proveedores: URL -> controlador (taller/views/proveedores.py)."""
from django.urls import path

from ..views import proveedores as v

urlpatterns = [
    path("", v.ProveedorList.as_view(), name="proveedor_list"),
    path("nuevo/", v.ProveedorCreate.as_view(), name="proveedor_create"),
    path("<int:pk>/editar/", v.ProveedorUpdate.as_view(), name="proveedor_update"),
    path("<int:pk>/baja/", v.ProveedorBaja.as_view(), name="proveedor_baja"),
    path("<int:pk>/reactivar/", v.ProveedorReactivar.as_view(), name="proveedor_reactivar"),
]
