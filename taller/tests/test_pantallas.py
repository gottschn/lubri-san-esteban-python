"""Tests: pantallas."""
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from taller.models import Cliente, Compra, Pago, Producto, Venta


class PantallasTests(TestCase):
    """Prueba de humo: con los datos del Excel cargados, todas las pantallas abren sin error."""

    def test_todas_las_pantallas_abren(self):
        """Prueba: todas las pantallas abren."""
        call_command("cargar_demo", stdout=StringIO())
        admin = User.objects.create_superuser("admin", "", "x")
        self.client.force_login(admin)
        venta, cliente, pago = Venta.objects.first(), Cliente.objects.first(), Pago.objects.first()
        producto, compra = Producto.objects.first(), Compra.objects.first()
        dueno = User.objects.get(username="dueno")
        urls = [reverse(n) for n in ["inicio", "cliente_list", "proveedor_list", "producto_list", "compra_list",
                                     "venta_list", "venta_create", "pago_list", "pago_create", "reportes",
                                     "auditoria_list", "usuario_list", "usuario_create", "cliente_create"]]
        urls += [reverse("cliente_detalle", args=[cliente.pk]), reverse("venta_remito", args=[venta.pk]),
                 reverse("venta_anular", args=[venta.pk]), reverse("pago_anular", args=[pago.pk]),
                 reverse("producto_movimientos", args=[producto.pk]), reverse("compra_anular", args=[compra.pk]),
                 reverse("usuario_update", args=[dueno.pk]), reverse("usuario_clave", args=[dueno.pk]),
                 reverse("usuario_baja", args=[dueno.pk]), reverse("cliente_baja", args=[cliente.pk]),
                 reverse("venta_list") + "?estado=deuda&page=1", reverse("cliente_list") + "?bajas=1",
                 reverse("cliente_update", args=[cliente.pk]), reverse("pago_list") + "?desde=2026-07-01",
                 reverse("reportes") + "?mes=2026-07"]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
