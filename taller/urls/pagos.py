"""Rutas de pagos: URL -> controlador (taller/views/pagos.py)."""
from django.urls import path

from ..views import pagos as v

# Los pagos pueden ser parciales o cubrir varias ventas. No se borran: se anulan.
urlpatterns = [
    path("", v.PagoList.as_view(), name="pago_list"),
    path("nuevo/", v.PagoCreate.as_view(), name="pago_create"),
    path("<int:pk>/anular/", v.PagoAnular.as_view(), name="pago_anular"),
]
