"""Tests: A cobrar (deudas por antigüedad) y recordatorio por WhatsApp."""
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.urls import reverse

from taller.models import Auditoria, Cliente
from taller.servicios import cuenta_corriente as cc

from .base import BaseTest, hace_dias


class ACobrarTests(BaseTest):
    """Deudas separadas por antigüedad y recordatorios."""

    def setUp(self):
        """Tres entregas sin pagar del mismo cliente: de hace 10, 45 y 90 días ($ 2.000 cada una)."""
        super().setUp()
        for dias in (10, 45, 90):
            self.vender([(self.bc, "1", "")], fecha=hace_dias(dias))

    def test_la_deuda_se_separa_por_antiguedad(self):
        """Prueba: cada entrega impaga suma en su tramo y se toma la más vieja para los días."""
        lista, totales = cc.a_cobrar()
        fila = lista[0]
        self.assertEqual(fila["dias"], 90)
        self.assertEqual(fila["tramos"], {"0-30": Decimal("2000"), "31-60": Decimal("2000"), "60+": Decimal("2000")})
        self.assertEqual(sum(totales.values()), Decimal("6000"))

    def test_un_pago_cubre_primero_lo_mas_viejo(self):
        """Prueba: un pago sin venta elegida cubre la entrega más vieja, que sale de 'más de 60'."""
        self.pagar(2000)
        fila = cc.a_cobrar()[0][0]
        self.assertEqual(fila["tramos"]["60+"], Decimal("0"))
        self.assertEqual(fila["dias"], 45)

    def test_primero_aparece_el_que_debe_hace_mas_tiempo(self):
        """Prueba: el orden es por antigüedad, no por monto."""
        otro = Cliente.objects.create(nombre="Debe poco pero hace mucho")
        self.vender([(self.ba, "1", "")], cliente=otro, fecha=hace_dias(200))
        self.assertEqual(cc.a_cobrar()[0][0]["cliente"], otro)

    def test_la_pantalla_muestra_tramos_y_filtra(self):
        """Prueba: la pantalla muestra al deudor y el filtro por tramo funciona."""
        respuesta = self.client.get(reverse("a_cobrar"))
        self.assertContains(respuesta, self.cliente.nombre)
        self.assertContains(respuesta, "Más de 60 días")
        al_dia = Cliente.objects.create(nombre="Cliente al día")
        self.vender([(self.bc, "1", "")], cliente=al_dia, fecha=hace_dias(5))
        self.assertNotContains(self.client.get(reverse("a_cobrar") + "?tramo=60%2B"), "Cliente al día")

    def test_recordar_abre_whatsapp_y_queda_anotado(self):
        """Prueba: Recordar redirige a wa.me con el mensaje y lo anota en la auditoría."""
        self.cliente.telefono = "381 555-1234"
        self.cliente.save()
        respuesta = self.client.get(reverse("recordar", args=[self.cliente.pk]))
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(respuesta["Location"].startswith("https://wa.me/549381"))
        self.assertIn("saldo%20pendiente", respuesta["Location"])
        self.assertTrue(Auditoria.objects.filter(accion="RECORDATORIO").exists())
        self.assertContains(self.client.get(reverse("a_cobrar")), "recordado el")

    def test_el_empleado_puede_ver_y_recordar(self):
        """Prueba: el Empleado (cobra y atiende) puede usar A cobrar."""
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("emple", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.client.get(reverse("a_cobrar")).status_code, 200)
        self.assertEqual(self.client.get(reverse("recordar", args=[self.cliente.pk])).status_code, 302)

    def test_sin_login_no_se_ve(self):
        """Prueba: sin iniciar sesión, lleva al login."""
        self.client.logout()
        self.assertEqual(self.client.get(reverse("a_cobrar")).status_code, 302)
