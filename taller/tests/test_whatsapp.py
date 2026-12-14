"""Tests: whatsapp."""

from django.urls import reverse

from taller.models import Venta

from .base import BaseTest


class WhatsAppTests(BaseTest):
    """Tests de whats app."""
    def test_numero_argentino_a_formato_whatsapp(self):
        """Prueba: numero argentino a formato whatsapp."""
        from taller.servicios.whatsapp import numero_whatsapp
        self.assertEqual(numero_whatsapp("11 2345-6789"), "5491123456789")
        self.assertEqual(numero_whatsapp("011 2345-6789"), "5491123456789")
        self.assertEqual(numero_whatsapp("+54 9 351 555-1234"), "5493515551234")
        self.assertEqual(numero_whatsapp(""), "")

    def test_cuenta_y_remito_tienen_link_de_whatsapp_con_el_mensaje(self):
        """Prueba: cuenta y remito tienen link de whatsapp con el mensaje."""
        from urllib.parse import unquote
        self.cliente.telefono = "11 2345-6789"
        self.cliente.save()
        self.vender([(self.bc, "2", "")])
        resp = self.client.get(reverse("cliente_detalle", args=[self.cliente.pk]))
        link = resp.context["whatsapp_url"]
        self.assertTrue(link.startswith("https://wa.me/5491123456789?text="))
        self.assertIn("Total a pagar: $ 4.000,00", unquote(link))
        self.assertIn("/cuenta/", unquote(link))  # incluye el link de solo lectura
        resp = self.client.get(reverse("venta_remito", args=[Venta.objects.get().pk]))
        self.assertIn("Estado: Pendiente (debe $ 4.000,00)", unquote(resp.context["whatsapp_url"]))

    def test_link_de_solo_lectura_sin_login(self):
        """Prueba: link de solo lectura sin login."""
        from taller.servicios.whatsapp import token_cliente
        self.vender([(self.bc, "2", "")])
        token = token_cliente(self.cliente)
        self.client.logout()
        resp = self.client.get(reverse("estado_publico", args=[token]))
        self.assertContains(resp, "Total a pagar")
        self.assertContains(resp, "4.000,00")
        self.assertContains(resp, "noindex")
        self.assertNotContains(resp, "admin")  # no muestra usuarios internos

    def test_link_alterado_vencido_o_de_cliente_dado_de_baja_no_funciona(self):
        """Prueba: link alterado vencido o de cliente dado de baja no funciona."""
        from unittest import mock

        from taller.servicios.whatsapp import token_cliente
        token = token_cliente(self.cliente)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("estado_publico", args=[token[:-2] + "xx"])).status_code, 404)
        import time
        dentro_de_un_anio = time.time() + 365 * 24 * 3600
        with mock.patch("time.time", return_value=dentro_de_un_anio):
            self.assertEqual(self.client.get(reverse("estado_publico", args=[token])).status_code, 404)
        self.cliente.dar_de_baja(self.admin, "Cerró")
        self.assertEqual(self.client.get(reverse("estado_publico", args=[token])).status_code, 404)
