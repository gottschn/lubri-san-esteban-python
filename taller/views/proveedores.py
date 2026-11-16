"""Proveedores: ABM con baja lógica."""

from django.db.models import Count, Q, Sum
from django.urls import reverse_lazy

from ..forms import ProveedorForm
from ..models import Proveedor
from ..servicios.excel import Pesos
from .base import AltaBase, BajaBase, ListadoBase, ModificacionBase, ReactivarBase


class ProveedorList(ListadoBase):
    model = Proveedor
    template_name = "taller/proveedores/lista.html"
    campos_busqueda = ["nombre", "telefono"]
    columnas_excel = [("Proveedor", lambda p: p.nombre), ("Teléfono", lambda p: p.telefono),
                      ("Observaciones", lambda p: p.observaciones), ("Compras", lambda p: p.cant_compras),
                      ("Total comprado", lambda p: Pesos(p.total_comprado or 0))]

    def get_queryset(self):
        vigente = Q(compras__anulada_el__isnull=True)  # las compras anuladas no suman
        return super().get_queryset().annotate(total_comprado=Sum("compras__total", filter=vigente),
                                               cant_compras=Count("compras", filter=vigente)).order_by("nombre")


class ProveedorCreate(AltaBase):
    model = Proveedor
    form_class = ProveedorForm
    success_url = reverse_lazy("proveedor_list")
    success_message = "Proveedor creado."
    titulo = "Nuevo proveedor"


class ProveedorUpdate(ModificacionBase):
    model = Proveedor
    form_class = ProveedorForm
    success_url = reverse_lazy("proveedor_list")
    success_message = "Proveedor actualizado."
    titulo = "Editar proveedor"


class ProveedorBaja(BajaBase):
    model = Proveedor
    success_url = reverse_lazy("proveedor_list")


class ProveedorReactivar(ReactivarBase):
    model = Proveedor
    success_url = reverse_lazy("proveedor_list")
