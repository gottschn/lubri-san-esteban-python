"""Tests: datos excel."""
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from taller.models import Cliente, Producto, Venta


class DatosExcelTests(TestCase):
    """La carga de datos reales tiene que dar los mismos totales que el Excel."""

    def test_totales_coinciden_con_el_excel(self):
        """Prueba: totales coinciden con el excel."""
        call_command("cargar_demo", stdout=StringIO())
        self.client.force_login(User.objects.get(username="dueno"))
        resp = self.client.get(reverse("reportes"))
        self.assertEqual(resp.context["entregado"], Decimal("1322500.00"))
        self.assertEqual(resp.context["deuda"], Decimal("172000.00"))
        self.assertEqual(resp.context["comprado"], Decimal("936084.00"))
        self.assertEqual(resp.context["caja"], Decimal("214416.00"))
        self.assertEqual(Producto.objects.get(nombre="Bidón 5 L").stock, 824)
        marcelo = Cliente.objects.get(nombre="Lubricentro Marcelo")
        resp = self.client.get(reverse("cliente_detalle", args=[marcelo.pk]))
        self.assertEqual(resp.context["deuda"], Decimal("74000.00"))

    def test_carga_del_excel_deja_el_historial_cuadrado(self):
        """Prueba: carga del excel deja el historial cuadrado."""
        call_command("cargar_demo", stdout=StringIO())
        call_command("verificar_stock", stdout=StringIO())   # lanza error si no cuadra
        bidon = Producto.objects.get(nombre="Bidón 5 L")
        self.assertEqual(bidon.movimientos.count(), 1 + 4 + 45)  # inicial + 4 compras de bidones + 45 ventas

    def test_historial_del_excel_en_orden_cronologico(self):
        """Recorriendo el historial por fecha, el saldo de cada movimiento tiene que ser
        el anterior más la cantidad (como un extracto bancario)."""
        call_command("cargar_demo", stdout=StringIO())
        saldo = 0
        for m in Producto.objects.get(nombre="Bidón 5 L").movimientos.order_by("fecha", "id"):
            saldo += m.cantidad
            self.assertEqual(m.stock_resultante, saldo, m)
        self.assertEqual(saldo, 824)

    def test_cargar_dos_veces_no_duplica(self):
        """Prueba: cargar dos veces no duplica."""
        call_command("cargar_demo", stdout=StringIO())
        call_command("cargar_demo", stdout=StringIO())
        self.assertEqual(Venta.objects.count(), 45)


class CargarDemoTests(TestCase):
    """Tests de cargar demo."""
    def test_cargar_demo_no_crea_administrador(self):
        """Prueba: cargar demo no crea administrador."""
        call_command("cargar_demo", stdout=StringIO())
        self.assertFalse(User.objects.filter(is_superuser=True).exists())
        self.assertTrue(User.objects.filter(username="dueno", is_superuser=False).exists())

    def test_el_excel_trae_los_precios_especiales(self):
        """Prueba: el excel trae los precios especiales."""
        call_command("cargar_demo", stdout=StringIO())
        mema = Cliente.objects.get(nombre="Mema")
        self.assertEqual(mema.precio_de(Producto.objects.get(codigo="bc")), Decimal("1500"))
