"""Formato de importes y fechas para mensajes, WhatsApp y Excel (sin depender de las vistas)."""
from decimal import Decimal

from django.utils.formats import number_format

DOS = Decimal("0.01")


def plata(valor):
    """Importe con 2 decimales (una suma vacía vuelve como None)."""
    return Decimal(valor or 0).quantize(DOS)


def pesos(valor):
    """Importe formateado para mensajes: 1322500 -> '$ 1.322.500,00'."""
    return "$ " + number_format(plata(valor), 2, force_grouping=True)
