"""
MODELO (la "M" de MVC): un archivo por parte del negocio. Cada clase es una tabla.
Django genera el SQL solo: `python manage.py makemigrations` + `migrate`.
Todo se importa desde acá, así el resto del código sigue usando `from taller.models import Venta`.
"""
from .auditoria import Auditoria
from .base import PRECIO_POSITIVO, TELEFONO, BajaLogica, BajaLogicaQuerySet, StockInsuficiente
from .clientes import Cliente, PrecioCliente
from .compras import Compra
from .pagos import Pago
from .productos import MovimientoStock, Producto
from .proveedores import Proveedor
from .ventas import Venta, VentaItem

__all__ = ["Auditoria", "BajaLogica", "BajaLogicaQuerySet", "Cliente", "Compra", "MovimientoStock", "Pago",
           "PRECIO_POSITIVO", "PrecioCliente", "Producto", "Proveedor", "StockInsuficiente", "TELEFONO", "Venta",
           "VentaItem"]
