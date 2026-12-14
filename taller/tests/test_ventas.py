"""Tests: ventas."""
from decimal import Decimal

from django.urls import reverse

from taller.models import MovimientoStock, Pago, Venta
from taller.servicios import cuenta_corriente as cc

from .base import BaseTest


class VentaTests(BaseTest):
    """Tests de venta."""
    def test_bc_y_ba_descuentan_del_mismo_stock_de_bidones(self):
        """Prueba: bc y ba descuentan del mismo stock de bidones."""
        self.vender([(self.bc, "3", ""), (self.ba, "2", "")])
        self.assertEqual(self.stock(), 5)

    def test_precio_de_lista_o_precio_acordado(self):
        """Prueba: precio de lista o precio acordado."""
        self.vender([(self.bc, "2", ""), (self.ba, "2", "1500")])
        venta = Venta.objects.get()
        self.assertEqual(venta.total, Decimal("7000"))  # 2 x 2000 + 2 x 1500

    def test_venta_queda_en_deuda_o_cobrada(self):
        """Prueba: venta queda en deuda o cobrada."""
        self.vender([(self.bc, "1", "")])
        self.vender([(self.bc, "1", "")], cobrada=True)
        fiada, cobrada = Venta.objects.order_by("id")
        self.assertEqual(self.estado(fiada).estado, cc.PENDIENTE)
        self.assertEqual(self.estado(cobrada).estado, cc.PAGADA)
        self.assertEqual(Pago.objects.get().venta, cobrada)  # cobrar en el momento = un pago aplicado a esa venta

    def test_stock_insuficiente_suma_bc_y_ba(self):
        """Prueba: stock insuficiente suma bc y ba."""
        resp = self.vender([(self.bc, "6", ""), (self.ba, "6", "")])
        self.assertContains(resp, "No hay stock suficiente de Bidón 5 L: pediste 12, quedan 10")
        self.assertEqual(Venta.objects.count(), 0)

    def test_venta_vacia_da_error(self):
        """Prueba: venta vacia da error."""
        resp = self.vender([])
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Venta.objects.count(), 0)

    def test_cobrar_venta(self):
        """Prueba: cobrar venta."""
        self.vender([(self.bc, "2", "")])
        venta = Venta.objects.get()
        # "Cobrar" abre el formulario de pago con el saldo de la venta ya cargado.
        resp = self.client.get(reverse("venta_cobrar", args=[venta.pk]))
        self.assertRedirects(resp, f"{reverse('pago_create')}?cliente={self.cliente.pk}&venta={venta.pk}&monto=4000.00",
                             fetch_redirect_response=False)
        self.pagar("4000", venta=venta)
        self.assertEqual(self.estado(venta).estado, cc.PAGADA)

    def test_anular_venta_devuelve_stock_sin_borrarla(self):
        """Prueba: anular venta devuelve stock sin borrarla."""
        self.vender([(self.bc, "4", "")])
        venta = Venta.objects.get()
        self.client.post(reverse("venta_anular", args=[venta.pk]), {"motivo": "Devolvió los bidones"})
        venta.refresh_from_db()
        self.assertEqual(self.stock(), 10)
        self.assertTrue(venta.anulada)  # sigue existiendo, marcada
        self.assertEqual((venta.anulada_por, venta.motivo_anulacion), (self.admin, "Devolvió los bidones"))

    def test_remito_y_cuenta_del_cliente(self):
        """Prueba: remito y cuenta del cliente."""
        self.vender([(self.bc, "2", "")])
        self.assertContains(self.client.get(reverse("venta_remito", args=[Venta.objects.get().pk])), "Remito de entrega")
        resp = self.client.get(reverse("cliente_detalle", args=[self.cliente.pk]))
        self.assertEqual(resp.context["deuda"], Decimal("4000.00"))

    def test_panel_muestra_deudores_y_stock_bajo(self):
        """Prueba: panel muestra deudores y stock bajo."""
        self.vender([(self.bc, "6", "")])  # quedan 4, por debajo del mínimo 5
        resp = self.client.get(reverse("inicio"))
        self.assertEqual(resp.context["deuda_total"], Decimal("12000.00"))
        self.assertEqual(resp.context["stock_bidones"], 4)
        self.assertEqual([p.nombre for p in resp.context["stock_bajo"]], ["Bidón 5 L"])


class AnulacionTests(BaseTest):
    """Tests de anulacion."""
    def anular(self, venta, motivo="Devolvió los bidones"):
        """Anula una venta desde la pantalla, con su motivo."""
        return self.client.post(reverse("venta_anular", args=[venta.pk]), {"motivo": motivo})

    def test_anulada_no_cuenta_en_deuda_ni_reportes(self):
        """Prueba: anulada no cuenta en deuda ni reportes."""
        self.vender([(self.bc, "2", "")])            # $ 4.000 en deuda
        self.anular(Venta.objects.get())
        self.assertEqual(self.client.get(reverse("inicio")).context["deuda_total"], Decimal("0.00"))
        reporte = self.client.get(reverse("reportes")).context
        self.assertEqual((reporte["entregado"], reporte["deuda"]), (Decimal("0.00"), Decimal("0.00")))
        cuenta = self.client.get(reverse("cliente_detalle", args=[self.cliente.pk])).context
        self.assertEqual(cuenta["deuda"], Decimal("0.00"))

    def test_motivo_obligatorio(self):
        """Prueba: motivo obligatorio."""
        self.vender([(self.bc, "2", "")])
        resp = self.anular(Venta.objects.get(), motivo="")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Venta.objects.get().anulada)
        self.assertEqual(self.stock(), 8)

    def test_no_se_anula_dos_veces(self):
        """Prueba: no se anula dos veces."""
        self.vender([(self.bc, "2", "")])
        venta = Venta.objects.get()
        self.anular(venta)
        self.anular(venta)  # el segundo intento no devuelve stock de nuevo
        self.assertEqual(self.stock(), 10)
        self.assertEqual(MovimientoStock.objects.filter(tipo="ANULACION").count(), 1)

    def test_anulada_no_se_puede_cobrar(self):
        """Prueba: anulada no se puede cobrar."""
        self.vender([(self.bc, "2", "")])
        venta = Venta.objects.get()
        self.anular(venta)
        self.assertContains(self.client.get(reverse("venta_cobrar", args=[venta.pk]), follow=True), "está anulada")
        self.pagar("4000", venta=venta)  # una venta anulada no se ofrece para aplicar pagos
        self.assertFalse(Pago.objects.exists())

    def test_filtro_anuladas_y_remito(self):
        """Prueba: filtro anuladas y remito."""
        self.vender([(self.bc, "2", "")])
        self.vender([(self.ba, "1", "")])
        anulada = Venta.objects.get(items__producto=self.bc)
        self.anular(anulada, motivo="Cliente equivocado")
        lista = self.client.get(reverse("venta_list"), {"estado": "anuladas"}).context["object_list"]
        self.assertEqual(list(lista), [anulada])
        deuda = self.client.get(reverse("venta_list"), {"estado": "deuda"}).context["object_list"]
        self.assertNotIn(anulada, deuda)
        self.assertContains(self.client.get(reverse("venta_remito", args=[anulada.pk])), "Cliente equivocado")
