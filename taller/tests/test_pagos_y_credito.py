"""Tests: pagos y credito."""
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from taller.models import Auditoria, Cliente, Pago, Venta
from taller.servicios import cuenta_corriente as cc

from .base import BaseTest, hace_dias


class PagosParcialesTests(BaseTest):
    """Un pago puede cubrir parte de una venta, varias ventas, o dejar saldo a favor."""

    def setUp(self):
        """Prepara los datos comunes de cada test."""
        super().setUp()
        self.vender([(self.bc, "2", "")], fecha=hace_dias(10))   # $ 4.000, la más vieja
        self.vender([(self.bc, "3", "")], fecha=hace_dias(5))    # $ 6.000
        self.vieja, self.nueva = Venta.objects.order_by("fecha")

    def test_pago_parcial(self):
        """Prueba: pago parcial."""
        self.pagar("1500")
        self.assertEqual((self.estado(self.vieja).estado, self.estado(self.vieja).saldo), (cc.PARCIAL, Decimal("2500")))
        self.assertEqual(self.estado(self.nueva).estado, cc.PENDIENTE)
        self.assertEqual(cc.cuenta_de(self.cliente).deuda, Decimal("8500"))

    def test_un_pago_cubre_varias_ventas_de_la_mas_vieja_a_la_mas_nueva(self):
        """Prueba: un pago cubre varias ventas de la mas vieja a la mas nueva."""
        self.pagar("5000")  # cubre los 4.000 de la vieja y 1.000 de la nueva
        self.assertEqual(self.estado(self.vieja).estado, cc.PAGADA)
        self.assertEqual(self.estado(self.nueva).saldo, Decimal("5000"))

    def test_pago_dirigido_a_una_venta_la_cubre_primero(self):
        """Prueba: pago dirigido a una venta la cubre primero."""
        self.pagar("6000", venta=self.nueva)
        self.assertEqual(self.estado(self.nueva).estado, cc.PAGADA)
        self.assertEqual(self.estado(self.vieja).estado, cc.PENDIENTE)

    def test_lo_que_sobra_queda_a_favor_y_cubre_la_proxima_venta(self):
        """Prueba: lo que sobra queda a favor y cubre la proxima venta."""
        self.pagar("12000")
        self.assertEqual(cc.cuenta_de(self.cliente).a_favor, Decimal("2000"))
        self.vender([(self.bc, "1", "")])  # $ 2.000: la cubre el saldo a favor
        self.assertEqual(self.estado(Venta.objects.latest("fecha")).estado, cc.PAGADA)
        self.assertEqual(cc.cuenta_de(self.cliente).saldo, Decimal("0"))

    def test_anular_pago_vuelve_la_deuda_sin_borrarlo(self):
        """Prueba: anular pago vuelve la deuda sin borrarlo."""
        self.pagar("4000")
        pago = Pago.objects.get()
        self.client.post(reverse("pago_anular", args=[pago.pk]), {"motivo": "Rebotó la transferencia"})
        pago.refresh_from_db()
        self.assertTrue(pago.anulada)
        self.assertEqual(cc.cuenta_de(self.cliente).deuda, Decimal("10000"))

    def test_anular_una_venta_pagada_deja_la_plata_a_favor(self):
        """Prueba: anular una venta pagada deja la plata a favor."""
        self.pagar("4000", venta=self.vieja)
        self.client.post(reverse("venta_anular", args=[self.vieja.pk]), {"motivo": "Devolvió todo"})
        # Los 4.000 ya no tienen esa venta: pasan a cubrir la otra.
        self.assertEqual(self.estado(self.nueva).saldo, Decimal("2000"))

    def test_pago_cero_negativo_o_de_otro_cliente(self):
        """Prueba: pago cero negativo o de otro cliente."""
        otro = Cliente.objects.create(nombre="Otro")
        for monto in ["0", "-5"]:
            self.pagar(monto)
        self.assertContains(self.pagar("100", venta=self.vieja, cliente=otro), "no de Otro")
        self.assertFalse(Pago.objects.exists())

    def test_cuenta_corriente_y_reportes(self):
        """Prueba: cuenta corriente y reportes."""
        self.pagar("5000")
        resp = self.client.get(reverse("cliente_detalle", args=[self.cliente.pk]))
        self.assertEqual((resp.context["deuda"], resp.context["cobrado"]), (Decimal("5000.00"), Decimal("5000.00")))
        self.assertEqual(resp.context["movimientos"][0]["saldo"], Decimal("5000"))  # lo más nuevo arriba
        resp = self.client.get(reverse("reportes"))
        self.assertEqual((resp.context["cobrado"], resp.context["deuda"]), (Decimal("5000.00"), Decimal("5000.00")))

    def test_filtros_del_listado_de_ventas(self):
        """Prueba: filtros del listado de ventas."""
        self.pagar("4000")
        con_saldo = self.client.get(reverse("venta_list") + "?estado=deuda").context["object_list"]
        pagadas = self.client.get(reverse("venta_list") + "?estado=pagadas").context["object_list"]
        self.assertEqual(([v.pk for v in con_saldo], [v.pk for v in pagadas]), ([self.nueva.pk], [self.vieja.pk]))


class LimiteCreditoTests(BaseTest):
    """Tests de limite credito."""
    def setUp(self):
        """Prepara los datos comunes de cada test."""
        super().setUp()
        call_command("crear_roles", stdout=StringIO())
        self.cliente.limite_credito = Decimal("5000")
        self.cliente.save()
        self.empleado = User.objects.create_user("empleado", password="x")
        self.empleado.groups.add(Group.objects.get(name="Empleado"))
        self.dueno = User.objects.create_user("dueno", password="x")
        self.dueno.groups.add(Group.objects.get(name="Dueño"))

    def test_empleado_no_puede_pasar_el_limite(self):
        """Prueba: empleado no puede pasar el limite."""
        self.client.force_login(self.empleado)
        self.vender([(self.bc, "2", "")])  # $ 4.000: entra
        resp = self.vender([(self.bc, "1", "")])  # llegaría a $ 6.000
        self.assertContains(resp, "su límite de crédito es $ 5.000,00")
        self.assertEqual(Venta.objects.count(), 1)

    def test_cobrada_en_el_momento_no_cuenta_para_el_limite(self):
        """Prueba: cobrada en el momento no cuenta para el limite."""
        self.client.force_login(self.empleado)
        self.vender([(self.bc, "4", "")], cobrada=True)
        self.assertEqual(Venta.objects.count(), 1)

    def test_dueno_puede_autorizar_y_queda_auditado(self):
        """Prueba: dueno puede autorizar y queda auditado."""
        self.client.force_login(self.dueno)
        self.assertContains(self.vender([(self.bc, "3", "")]), "Autorizar aunque supere")
        self.client.post  # sin tildar no pasa; tildando sí:
        datos_extra = {"autorizar_exceso": "on"}
        resp = self.client.post(reverse("venta_create"), {
            "cliente": self.cliente.pk, "fecha": timezone.localdate().isoformat(), "medio": "EFECTIVO",
            "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS": "0", "items-MIN_NUM_FORMS": "1",
            "items-MAX_NUM_FORMS": "1000", "items-0-producto": self.bc.pk, "items-0-cantidad": "3",
            "items-0-precio_unitario": "", **datos_extra})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Auditoria.objects.filter(accion="LIMITE_SUPERADO").exists())

    def test_empleado_no_ve_ni_cambia_el_limite(self):
        """Prueba: empleado no ve ni cambia el limite."""
        self.client.force_login(self.empleado)
        resp = self.client.get(reverse("cliente_update", args=[self.cliente.pk]))
        self.assertNotIn("limite_credito", resp.context["form"].fields)
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", "limite_credito": "999999"})
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.limite_credito, Decimal("5000"))
