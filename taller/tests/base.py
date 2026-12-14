"""Datos y ayudas comunes a los tests: cliente, proveedor, bidón con stock, bc/ba y un usuario."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from taller.models import (
    Cliente,
    MovimientoStock,
    Producto,
    Proveedor,
    Venta,
)
from taller.servicios import cuenta_corriente as cc


def hace_dias(dias):
    """Fecha de hace N días, en el formato del formulario (2026-11-16)."""
    return (timezone.localdate() - timedelta(days=dias)).isoformat()


class BaseTest(TestCase):
    """Datos comunes: un cliente, un proveedor, el bidón 5 L (con stock) y sus dos
    variantes bc y ba, y un usuario dueño (superusuario)."""

    def setUp(self):
        """Prepara los datos comunes de cada test."""
        self.admin = User.objects.create_superuser("admin", "", "admin1234")
        self.client.force_login(self.admin)
        self.cliente = Cliente.objects.create(nombre="Lubricentro Colón")
        self.proveedor = Proveedor.objects.create(nombre="Cyntia")
        self.bidon = Producto.objects.create(nombre="Bidón 5 L", stock_minimo=5)
        self.bidon.mover_stock(10, MovimientoStock.INICIAL)  # el stock siempre entra por el historial
        self.bc = Producto.objects.create(nombre="Bidón color", codigo="bc", precio_venta=Decimal("2000"), stock_de=self.bidon)
        self.ba = Producto.objects.create(nombre="Bidón de agua", codigo="ba", precio_venta=Decimal("1800"), stock_de=self.bidon)

    def stock(self):
        """Stock actual del bidón, leído de la base."""
        self.bidon.refresh_from_db()
        return self.bidon.stock

    def vender(self, renglones, cobrada=False, cliente=None, fecha=None):
        """POST del formulario de venta. renglones = [(producto, cantidad, precio o "")]."""
        datos = {"cliente": (cliente or self.cliente).pk, "fecha": fecha or timezone.localdate().isoformat(),
                 "items-TOTAL_FORMS": "3", "items-INITIAL_FORMS": "0",
                 "items-MIN_NUM_FORMS": "1", "items-MAX_NUM_FORMS": "1000"}
        if cobrada:
            datos["cobrada"] = "on"
        for i in range(3):
            prod, cant, precio = renglones[i] if i < len(renglones) else (None, "1", "")
            datos[f"items-{i}-producto"] = prod.pk if prod else ""
            datos[f"items-{i}-cantidad"] = cant
            datos[f"items-{i}-precio_unitario"] = precio
        return self.client.post(reverse("venta_create"), datos)

    def pagar(self, monto, venta=None, cliente=None, fecha=None, medio="EFECTIVO", **extra):
        """POST del formulario de pago."""
        datos = {"cliente": (cliente or self.cliente).pk, "fecha": fecha or timezone.localdate().isoformat(),
                 "monto": str(monto), "medio": medio, "venta": venta.pk if venta else "", "observacion": "", **extra}
        return self.client.post(reverse("pago_create"), datos)

    def estado(self, venta):
        """Estado de pago calculado de una venta."""
        return cc.con_estado([Venta.objects.get(pk=venta.pk)])[0]
