"""Tests: stock."""
from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.urls import reverse

from taller.models import Compra, MovimientoStock, Producto, StockInsuficiente, Venta

from .base import BaseTest


class StockNuncaNegativoTests(BaseTest):
    """El stock no puede quedar negativo por ningún camino."""

    def comprar(self, cantidad=100, total="70000", producto=None):
        """Carga una compra desde la pantalla."""
        return self.client.post(reverse("compra_create"), {
            "proveedor": self.proveedor.pk, "fecha": "2026-11-01",
            "producto": (producto or self.bidon).pk, "cantidad": cantidad, "total": total})

    def editar_compra(self, compra, cantidad, producto=None):
        """Edita una compra desde la pantalla."""
        return self.client.post(reverse("compra_update", args=[compra.pk]), {
            "proveedor": self.proveedor.pk, "fecha": "2026-11-01",
            "producto": (producto or self.bidon).pk, "cantidad": cantidad, "total": "7000"})

    def test_no_se_anula_una_compra_ya_vendida(self):
        """Prueba: no se anula una compra ya vendida."""
        self.comprar(100)                      # stock 110
        self.vender([(self.bc, "105", "")])    # stock 5
        resp = self.client.post(reverse("compra_anular", args=[Compra.objects.get().pk]),
                                {"motivo": "Error de carga"}, follow=True)
        self.assertContains(resp, "parte de esta compra ya se vendió")
        self.assertEqual(self.stock(), 5)
        self.assertFalse(Compra.objects.get().anulada)  # la transacción se deshizo entera

    def test_no_se_achica_una_compra_por_debajo_de_lo_vendido(self):
        """Prueba: no se achica una compra por debajo de lo vendido."""
        self.comprar(100)
        self.vender([(self.bc, "105", "")])
        resp = self.editar_compra(Compra.objects.get(), 10)
        self.assertContains(resp, "parte de esta compra ya se vendió")
        self.assertEqual(self.stock(), 5)
        self.assertEqual(Compra.objects.get().cantidad, 100)  # no se guardó el cambio

    def test_agrandar_una_compra_con_poco_stock_mueve_solo_la_diferencia(self):
        """Prueba: agrandar una compra con poco stock mueve solo la diferencia."""
        self.comprar(100)
        self.vender([(self.bc, "105", "")])    # quedan 5: restar 100 primero fallaría
        self.editar_compra(Compra.objects.get(), 120)
        self.assertEqual(self.stock(), 25)

    def test_cambiar_el_producto_de_una_compra_mueve_el_stock_entre_ambos(self):
        """Prueba: cambiar el producto de una compra mueve el stock entre ambos."""
        botella = Producto.objects.create(nombre="Botella 1 L")
        self.comprar(50, producto=botella)
        self.editar_compra(Compra.objects.get(), 50, producto=self.bidon)
        botella.refresh_from_db()
        self.assertEqual((botella.stock, self.stock()), (0, 60))

    def test_producto_no_acepta_stock_negativo(self):
        """Prueba: producto no acepta stock negativo."""
        resp = self.client.post(reverse("producto_update", args=[self.bidon.pk]),
                                {"nombre": "Bidón 5 L", "stock": "-50", "stock_minimo": "5"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.stock(), 10)

    def test_el_modelo_no_resta_mas_de_lo_que_hay(self):
        """Prueba: el modelo no resta mas de lo que hay."""
        # Simula dos ventas a la vez: la segunda llega cuando ya no alcanza.
        with self.assertRaises(StockInsuficiente):
            self.bc.mover_stock(-11, MovimientoStock.VENTA)
        self.assertEqual(self.stock(), 10)

    def test_la_base_de_datos_rechaza_stock_negativo(self):
        """Prueba: la base de datos rechaza stock negativo."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            Producto.objects.filter(pk=self.bidon.pk).update(stock=-1)

    def test_venta_sin_stock_al_guardar_no_deja_nada_a_medias(self):
        """Prueba: venta sin stock al guardar no deja nada a medias."""
        # El formulario validó con stock 10, pero antes de guardar otro vendió 8.
        from unittest import mock
        original = Producto.mover_stock

        def otro_vendio_antes(producto, cantidad, *args, **kwargs):
            """Simula que otra persona vendió justo antes de guardar."""
            Producto.objects.filter(pk=self.bidon.pk).update(stock=2)
            return original(producto, cantidad, *args, **kwargs)

        with mock.patch.object(Producto, "mover_stock", otro_vendio_antes):
            resp = self.vender([(self.bc, "5", "")])
        self.assertContains(resp, "No hay stock suficiente de Bidón 5 L")
        self.assertEqual(Venta.objects.count(), 0)  # la transacción se deshizo entera

    def test_pasar_a_tomar_stock_de_otro_no_borra_unidades_en_silencio(self):
        """Prueba: pasar a tomar stock de otro no borra unidades en silencio."""
        botella = Producto.objects.create(nombre="Botella 1 L", stock=30)
        resp = self.client.post(reverse("producto_update", args=[botella.pk]),
                                {"nombre": "Botella 1 L", "stock": "30", "stock_minimo": "0", "stock_de": self.bidon.pk})
        self.assertContains(resp, "no lleva stock propio")
        botella.refresh_from_db()
        self.assertEqual((botella.stock, botella.stock_de), (30, None))

    def test_no_se_cambia_de_donde_descuenta_un_producto_con_ventas(self):
        """Prueba: no se cambia de donde descuenta un producto con ventas."""
        self.vender([(self.bc, "1", "")])
        otro = Producto.objects.create(nombre="Bidón 10 L", stock=5)
        resp = self.client.post(reverse("producto_update", args=[self.bc.pk]),
                                {"nombre": "Bidón color", "codigo": "bc", "precio_venta": "2000",
                                 "stock": "0", "stock_minimo": "0", "stock_de": otro.pk})
        self.assertContains(resp, "ya tiene compras o ventas")


class HistorialStockTests(BaseTest):
    """Cada cambio de stock deja un movimiento, y la suma de los movimientos da el stock."""

    def comprar(self, cantidad=100):
        """Carga una compra desde la pantalla."""
        self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                    "producto": self.bidon.pk, "cantidad": cantidad, "total": "70000"})

    def movimientos(self):
        """Historial de stock del bidón: (tipo, cantidad, stock resultante)."""
        return list(MovimientoStock.objects.filter(producto=self.bidon).order_by("id")
                    .values_list("tipo", "cantidad", "stock_resultante"))

    def assertHistorialCuadra(self):
        """Verifica que la suma del historial sea igual al stock."""
        suma = sum(m.cantidad for m in MovimientoStock.objects.filter(producto=self.bidon))
        self.assertEqual(suma, self.stock())

    def test_cada_operacion_deja_su_movimiento(self):
        """Prueba: cada operacion deja su movimiento."""
        self.comprar(100)                                          # +100 -> 110
        self.vender([(self.bc, "30", ""), (self.ba, "5", "")])     # -30, -5 -> 75
        venta = Venta.objects.get()
        self.client.post(reverse("venta_anular", args=[venta.pk]), {"motivo": "Error de carga"})  # +30, +5 -> 110
        compra = Compra.objects.get()
        self.client.post(reverse("compra_update", args=[compra.pk]), {   # 100 -> 90: -10 -> 100
            "proveedor": self.proveedor.pk, "fecha": "2026-11-01", "producto": self.bidon.pk,
            "cantidad": 90, "total": "63000"})
        self.client.post(reverse("compra_anular", args=[compra.pk]), {"motivo": "Devuelta al proveedor"})  # -90 -> 10
        self.assertEqual(self.movimientos(), [
            ("INICIAL", 10, 10), ("COMPRA", 100, 110), ("VENTA", -30, 80), ("VENTA", -5, 75),
            ("ANULACION", 30, 105), ("ANULACION", 5, 110), ("EDICION_COMPRA", -10, 100),
            ("ANULACION_COMPRA", -90, 10),
        ])
        self.assertHistorialCuadra()

    def test_movimiento_guarda_usuario_y_origen(self):
        """Prueba: movimiento guarda usuario y origen."""
        self.vender([(self.bc, "3", "")])
        m = MovimientoStock.objects.get(tipo=MovimientoStock.VENTA)
        self.assertEqual((m.usuario, m.venta, m.producto), (self.admin, Venta.objects.get(), self.bidon))
        self.assertIn("Lubricentro Colón", m.detalle)

    def test_ajuste_manual_queda_registrado(self):
        """Prueba: ajuste manual queda registrado."""
        self.client.post(reverse("producto_update", args=[self.bidon.pk]),
                         {"nombre": "Bidón 5 L", "stock": "7", "stock_minimo": "5"})
        ultimo = MovimientoStock.objects.filter(producto=self.bidon).first()   # orden: más nuevo primero
        self.assertEqual((ultimo.tipo, ultimo.cantidad, self.stock()), ("AJUSTE", -3, 7))
        self.assertHistorialCuadra()

    def test_alta_de_producto_con_stock_inicial(self):
        """Prueba: alta de producto con stock inicial."""
        self.client.post(reverse("producto_create"), {"nombre": "Botella 1 L", "stock": "40", "stock_minimo": "0"})
        botella = Producto.objects.get(nombre="Botella 1 L")
        self.assertEqual((botella.stock, botella.movimientos.get().tipo), (40, "INICIAL"))

    def test_una_venta_fallida_no_deja_movimientos(self):
        """Prueba: una venta fallida no deja movimientos."""
        antes = MovimientoStock.objects.count()
        self.vender([(self.bc, "50", "")])  # no hay stock
        self.assertEqual(MovimientoStock.objects.count(), antes)

    def test_pantalla_de_movimientos(self):
        """Prueba: pantalla de movimientos."""
        self.vender([(self.bc, "3", "")])
        # Desde el bc se ve el historial del bidón 5 L, que es el que lleva el stock.
        resp = self.client.get(reverse("producto_movimientos", args=[self.bc.pk]))
        self.assertContains(resp, "Movimientos · Bidón 5 L")
        self.assertContains(resp, "Venta #")

    def test_verificar_stock_detecta_cambios_por_fuera_de_la_app(self):
        """Prueba: verificar stock detecta cambios por fuera de la app."""
        call_command("verificar_stock", stdout=StringIO())   # todo cuadra: no lanza error
        Producto.objects.filter(pk=self.bidon.pk).update(stock=99)  # como si lo cambiaran en DBeaver
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("verificar_stock", stdout=StringIO())
