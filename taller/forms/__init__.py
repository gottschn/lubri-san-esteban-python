"""
Formularios: Django los arma solo a partir del modelo (ModelForm), incluida la validación
(campos obligatorios, nombres únicos, importes > 0). En cada archivo están las validaciones
propias del negocio. Todo se importa desde acá: `from taller.forms import VentaForm`.
"""
from .base import (
                   AnulacionForm,
                   BajaForm,
                   BootstrapMixin,
                   BootstrapModelForm,
                   FechaInput,
                   NombreUnicoMixin,
                   validar_no_futura,
)
from .clientes import ClienteForm
from .compras import CompraForm
from .pagos import PagoForm
from .productos import ProductoForm
from .proveedores import ProveedorForm
from .usuarios import ROLES, RolMixin, UsuarioClaveForm, UsuarioCrearForm, UsuarioEditarForm
from .ventas import BaseVentaItemFormSet, VentaForm, VentaItemForm, VentaItemFormSet

__all__ = ["AnulacionForm", "BajaForm", "BaseVentaItemFormSet", "BootstrapMixin", "BootstrapModelForm", "ClienteForm",
           "CompraForm", "FechaInput", "NombreUnicoMixin", "PagoForm", "ProductoForm", "ProveedorForm", "ROLES",
           "RolMixin", "UsuarioClaveForm", "UsuarioCrearForm", "UsuarioEditarForm", "VentaForm", "VentaItemForm",
           "VentaItemFormSet", "validar_no_futura"]
