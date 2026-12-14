"""Tests: excel precios resumen."""
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from taller.models import (
    Auditoria,
    Venta,
)

from .base import BaseTest, hace_dias


class ExcelTests(BaseTest):
    """Tests de excel."""
    def setUp(self):
        """Prepara los datos comunes de cada test."""
        super().setUp()
        self.vender([(self.bc, "2", "")], fecha=hace_dias(40))
        self.vender([(self.ba, "1", "")], fecha=hace_dias(1))

    def leer(self, resp):
        """Abre el Excel de la respuesta y devuelve sus filas."""
        from io import BytesIO

        from openpyxl import load_workbook
        self.assertEqual(resp["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return load_workbook(BytesIO(resp.content)).active

    def test_exporta_todo_lo_filtrado_con_importes_como_numeros(self):
        """Prueba: exporta todo lo filtrado con importes como numeros."""
        hoja = self.leer(self.client.get(reverse("venta_list") + "?formato=xlsx"))
        self.assertEqual(hoja["A1"].value, "N°")
        self.assertEqual(hoja.max_row, 3)  # encabezado + 2 ventas
        totales = sorted(hoja.cell(row=r, column=6).value for r in (2, 3))
        self.assertEqual(totales, [1800, 4000])  # números, no texto: se pueden sumar en Excel
        self.assertTrue(Auditoria.objects.filter(accion="EXPORTAR").exists())

    def test_filtro_por_fechas(self):
        """Prueba: filtro por fechas."""
        desde = (timezone.localdate() - timedelta(days=7)).isoformat()
        resp = self.client.get(reverse("venta_list") + f"?desde={desde}")
        self.assertEqual(len(resp.context["object_list"]), 1)
        hoja = self.leer(self.client.get(reverse("venta_list") + f"?desde={desde}&formato=xlsx"))
        self.assertEqual(hoja.max_row, 2)

    def test_cuenta_corriente_a_excel(self):
        """Prueba: cuenta corriente a excel."""
        hoja = self.leer(self.client.get(reverse("cliente_detalle", args=[self.cliente.pk]) + "?formato=xlsx"))
        self.assertEqual(hoja.cell(row=hoja.max_row, column=5).value, 5800)  # saldo final

    def test_el_empleado_no_exporta(self):
        """Prueba: el empleado no exporta."""
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.client.get(reverse("venta_list") + "?formato=xlsx").status_code, 403)
        self.assertNotContains(self.client.get(reverse("venta_list")), "formato=xlsx")


class PrecioClienteTests(BaseTest):
    """Tests de precio cliente."""
    def test_precio_especial_se_usa_al_vender_y_queda_auditado(self):
        """Prueba: precio especial se usa al vender y queda auditado."""
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", f"precio_{self.bc.pk}": "1500"})
        self.vender([(self.bc, "2", ""), (self.ba, "1", "")])
        self.assertEqual(Venta.objects.get().total, Decimal("4800"))  # 2 x 1500 especial + 1 x 1800 lista
        self.assertTrue(Auditoria.objects.filter(accion="PRECIO_CLIENTE").exists())

    def test_vacio_vuelve_al_precio_de_lista_sin_borrar(self):
        """Prueba: vacio vuelve al precio de lista sin borrar."""
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", f"precio_{self.bc.pk}": "1500"})
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", f"precio_{self.bc.pk}": ""})
        self.assertEqual(self.cliente.precio_de(self.bc), Decimal("2000"))
        self.assertTrue(self.cliente.precios.filter(producto=self.bc, precio__isnull=True).exists())

    def test_el_empleado_no_ve_los_precios(self):
        """Prueba: el empleado no ve los precios."""
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        resp = self.client.get(reverse("cliente_update", args=[self.cliente.pk]))
        self.assertFalse(any(n.startswith("precio_") for n in resp.context["form"].fields))


class ResumenTests(BaseTest):
    """Tests de resumen."""
    def test_comando_y_boton_del_panel(self):
        """Prueba: comando y boton del panel."""
        self.vender([(self.bc, "2", "")])
        salida = StringIO()
        call_command("resumen_semanal", stdout=salida)
        self.assertIn("Vendido: $ 4.000,00", salida.getvalue())
        self.assertIn("Lubricentro Colón: $ 4.000,00", salida.getvalue())
        self.assertTrue(self.client.get(reverse("inicio")).context["resumen_whatsapp"].startswith("https://wa.me/"))

    def test_mail(self):
        """Prueba: mail."""
        from django.core import mail
        from django.core.management.base import CommandError
        from django.test import override_settings
        with override_settings(EMAIL_HOST=""):
            with self.assertRaises(CommandError):
                call_command("resumen_semanal", email=["papa@ejemplo.com"], stdout=StringIO())
        with override_settings(EMAIL_HOST="smtp.ejemplo.com",
                               EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"):
            call_command("resumen_semanal", email=["papa@ejemplo.com"], stdout=StringIO())
        self.assertEqual(mail.outbox[0].to, ["papa@ejemplo.com"])
