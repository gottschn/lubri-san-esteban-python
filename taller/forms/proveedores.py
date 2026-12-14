"""Formulario de proveedores."""

from ..models import Proveedor
from .base import BootstrapModelForm, NombreUnicoMixin


class ProveedorForm(NombreUnicoMixin, BootstrapModelForm):
    """Alta y edición de proveedores."""
    class Meta:
        """Modelo y campos del formulario."""
        model = Proveedor
        fields = ["nombre", "telefono", "observaciones"]
