"""Formulario de proveedores."""

from ..models import Proveedor
from .base import BootstrapModelForm, NombreUnicoMixin


class ProveedorForm(NombreUnicoMixin, BootstrapModelForm):
    class Meta:
        model = Proveedor
        fields = ["nombre", "telefono", "observaciones"]
