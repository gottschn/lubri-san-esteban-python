"""Tests: compras."""
from decimal import Decimal

from django.urls import reverse

from taller.models import Compra

from .base import BaseTest


class CompraTests(BaseTest):
    def datos(self, cantidad=100, total="70000"):
        return {"proveedor": self.proveedor.pk, "fecha": "2026-08-15", "producto": self.bidon.pk,
                "cantidad": cantidad, "total": total}

    def test_compra_suma_stock_y_calcula_precio_unitario(self):
        self.client.post(reverse("compra_create"), self.datos())
        self.assertEqual(self.stock(), 110)
        self.assertEqual(Compra.objects.get().precio_unitario, Decimal("700.00"))

    def test_editar_compra_ajusta_stock(self):
        self.client.post(reverse("compra_create"), self.datos())
        self.client.post(reverse("compra_update", args=[Compra.objects.get().pk]), self.datos(cantidad=40))
        self.assertEqual(self.stock(), 50)

    def test_anular_compra_resta_stock_sin_borrarla(self):
        self.client.post(reverse("compra_create"), self.datos())
        compra = Compra.objects.get()
        self.client.post(reverse("compra_anular", args=[compra.pk]), {"motivo": "Factura duplicada"})
        compra.refresh_from_db()
        self.assertEqual(self.stock(), 10)
        self.assertTrue(compra.anulada)

    def test_no_se_puede_comprar_bc_directamente(self):
        datos = self.datos()
        datos["producto"] = self.bc.pk  # bc no tiene stock propio
        resp = self.client.post(reverse("compra_create"), datos)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Compra.objects.count(), 0)
