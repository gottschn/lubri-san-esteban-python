"""Rutas de ventas: URL -> controlador (taller/views/ventas.py)."""
from django.urls import path

from ..views import ventas as v

# Las ventas no se editan ni se borran: se anulan (quedan registradas). "Cobrar" abre un pago.
urlpatterns = [
    path("", v.VentaList.as_view(), name="venta_list"),
    path("nueva/", v.VentaCreate.as_view(), name="venta_create"),
    path("<int:pk>/", v.VentaRemito.as_view(), name="venta_remito"),
    path("<int:pk>/cobrar/", v.VentaCobrar.as_view(), name="venta_cobrar"),
    path("<int:pk>/anular/", v.VentaAnular.as_view(), name="venta_anular"),
]
