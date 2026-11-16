"""
Tests automáticos. Se corren con:  python manage.py test
Django crea una base de datos temporal, corre cada test y la borra.
"""
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import cuenta_corriente as cc
from .models import (Auditoria, Cliente, Compra, MovimientoStock, Pago, Producto, Proveedor, StockInsuficiente,
                     Venta)


class BaseTest(TestCase):
    """Datos comunes: un cliente, un proveedor, el bidón 5 L (con stock) y sus dos
    variantes bc y ba, y un usuario dueño (superusuario)."""

    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "", "admin1234")
        self.client.force_login(self.admin)
        self.cliente = Cliente.objects.create(nombre="Lubricentro Colón")
        self.proveedor = Proveedor.objects.create(nombre="Cyntia")
        self.bidon = Producto.objects.create(nombre="Bidón 5 L", stock_minimo=5)
        self.bidon.mover_stock(10, MovimientoStock.INICIAL)  # el stock siempre entra por el historial
        self.bc = Producto.objects.create(nombre="Bidón color", codigo="bc", precio_venta=Decimal("2000"), stock_de=self.bidon)
        self.ba = Producto.objects.create(nombre="Bidón de agua", codigo="ba", precio_venta=Decimal("1800"), stock_de=self.bidon)

    def stock(self):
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
        return cc.con_estado([Venta.objects.get(pk=venta.pk)])[0]


class LoginTests(TestCase):
    def test_sin_login_redirige_al_login(self):
        resp = self.client.get(reverse("cliente_list"))
        self.assertRedirects(resp, "/login/?next=/clientes/")

    def test_login_correcto(self):
        User.objects.create_user("empleado", password="clave12345")
        resp = self.client.post(reverse("login"), {"username": "empleado", "password": "clave12345"})
        self.assertRedirects(resp, reverse("inicio"))

    def test_login_incorrecto(self):
        resp = self.client.post(reverse("login"), {"username": "nadie", "password": "x"})
        self.assertContains(resp, "Usuario o contraseña incorrectos")


class AbmTests(BaseTest):
    def test_todas_las_pantallas_cargan(self):
        for nombre in ["inicio", "cliente_list", "proveedor_list", "producto_list", "compra_list",
                       "venta_list", "reportes", "cliente_create", "proveedor_create",
                       "producto_create", "compra_create", "venta_create"]:
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)
        self.assertEqual(self.client.get(reverse("cliente_detalle", args=[self.cliente.pk])).status_code, 200)

    def test_alta_modificacion_y_baja_de_cliente(self):
        self.client.post(reverse("cliente_create"), {"nombre": "Café Alejo", "tipo": "COMERCIO"})
        nuevo = Cliente.objects.get(nombre="Café Alejo")
        self.client.post(reverse("cliente_update", args=[nuevo.pk]),
                         {"nombre": "Café Alejo", "tipo": "COMERCIO", "telefono": "381-111"})
        nuevo.refresh_from_db()
        self.assertEqual(nuevo.telefono, "381-111")
        self.client.post(reverse("cliente_baja", args=[nuevo.pk]), {"motivo": "Cerró el local"})
        nuevo.refresh_from_db()
        self.assertFalse(nuevo.activo)                      # dado de baja...
        self.assertTrue(Cliente.objects.filter(pk=nuevo.pk).exists())   # ...pero sigue en la base

    def test_nombre_de_cliente_repetido_no_se_guarda(self):
        resp = self.client.post(reverse("cliente_create"), {"nombre": "Lubricentro Colón", "tipo": "LUBRICENTRO"})
        self.assertEqual(resp.status_code, 200)  # vuelve a mostrar el formulario con error
        self.assertEqual(Cliente.objects.count(), 1)

    def test_cliente_con_ventas_se_da_de_baja_y_conserva_su_historial(self):
        self.vender([(self.bc, "1", "")])
        self.client.post(reverse("cliente_baja", args=[self.cliente.pk]), {"motivo": "Ya no compra"})
        self.cliente.refresh_from_db()
        self.assertFalse(self.cliente.activo)
        self.assertEqual(Venta.objects.get().cliente, self.cliente)  # la venta sigue apuntando a él

    def test_buscador(self):
        self.assertContains(self.client.get(reverse("cliente_list"), {"q": "colón"}), "Lubricentro Colón")
        self.assertContains(self.client.get(reverse("cliente_list"), {"q": "zzz"}), "No hay clientes")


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


class VentaTests(BaseTest):
    def test_bc_y_ba_descuentan_del_mismo_stock_de_bidones(self):
        self.vender([(self.bc, "3", ""), (self.ba, "2", "")])
        self.assertEqual(self.stock(), 5)

    def test_precio_de_lista_o_precio_acordado(self):
        self.vender([(self.bc, "2", ""), (self.ba, "2", "1500")])
        venta = Venta.objects.get()
        self.assertEqual(venta.total, Decimal("7000"))  # 2 x 2000 + 2 x 1500

    def test_venta_queda_en_deuda_o_cobrada(self):
        self.vender([(self.bc, "1", "")])
        self.vender([(self.bc, "1", "")], cobrada=True)
        fiada, cobrada = Venta.objects.order_by("id")
        self.assertEqual(self.estado(fiada).estado, cc.PENDIENTE)
        self.assertEqual(self.estado(cobrada).estado, cc.PAGADA)
        self.assertEqual(Pago.objects.get().venta, cobrada)  # cobrar en el momento = un pago aplicado a esa venta

    def test_stock_insuficiente_suma_bc_y_ba(self):
        resp = self.vender([(self.bc, "6", ""), (self.ba, "6", "")])
        self.assertContains(resp, "No hay stock suficiente de Bidón 5 L: pediste 12, quedan 10")
        self.assertEqual(Venta.objects.count(), 0)

    def test_venta_vacia_da_error(self):
        resp = self.vender([])
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Venta.objects.count(), 0)

    def test_cobrar_venta(self):
        self.vender([(self.bc, "2", "")])
        venta = Venta.objects.get()
        # "Cobrar" abre el formulario de pago con el saldo de la venta ya cargado.
        resp = self.client.get(reverse("venta_cobrar", args=[venta.pk]))
        self.assertRedirects(resp, f"{reverse('pago_create')}?cliente={self.cliente.pk}&venta={venta.pk}&monto=4000.00",
                             fetch_redirect_response=False)
        self.pagar("4000", venta=venta)
        self.assertEqual(self.estado(venta).estado, cc.PAGADA)

    def test_anular_venta_devuelve_stock_sin_borrarla(self):
        self.vender([(self.bc, "4", "")])
        venta = Venta.objects.get()
        self.client.post(reverse("venta_anular", args=[venta.pk]), {"motivo": "Devolvió los bidones"})
        venta.refresh_from_db()
        self.assertEqual(self.stock(), 10)
        self.assertTrue(venta.anulada)  # sigue existiendo, marcada
        self.assertEqual((venta.anulada_por, venta.motivo_anulacion), (self.admin, "Devolvió los bidones"))

    def test_remito_y_cuenta_del_cliente(self):
        self.vender([(self.bc, "2", "")])
        self.assertContains(self.client.get(reverse("venta_remito", args=[Venta.objects.get().pk])), "Remito de entrega")
        resp = self.client.get(reverse("cliente_detalle", args=[self.cliente.pk]))
        self.assertEqual(resp.context["deuda"], Decimal("4000.00"))

    def test_panel_muestra_deudores_y_stock_bajo(self):
        self.vender([(self.bc, "6", "")])  # quedan 4, por debajo del mínimo 5
        resp = self.client.get(reverse("inicio"))
        self.assertEqual(resp.context["deuda_total"], Decimal("12000.00"))
        self.assertEqual(resp.context["stock_bidones"], 4)
        self.assertEqual([p.nombre for p in resp.context["stock_bajo"]], ["Bidón 5 L"])


class DatosExcelTests(TestCase):
    """La carga de datos reales tiene que dar los mismos totales que el Excel."""

    def test_totales_coinciden_con_el_excel(self):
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
        call_command("cargar_demo", stdout=StringIO())
        call_command("cargar_demo", stdout=StringIO())
        self.assertEqual(Venta.objects.count(), 45)


class RolesTests(BaseTest):
    def setUp(self):
        super().setUp()
        call_command("crear_roles", stdout=StringIO())
        self.empleado = User.objects.create_user("empleado", password="x")
        self.empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(self.empleado)

    def test_empleado_vende_y_cobra(self):
        self.assertEqual(self.vender([(self.bc, "1", "")]).status_code, 302)
        venta = Venta.objects.get()
        self.assertEqual(self.client.get(reverse("venta_cobrar", args=[venta.pk]), follow=True).status_code, 200)
        self.assertEqual(self.pagar("2000", venta=venta).status_code, 302)
        self.assertEqual(self.estado(venta).estado, cc.PAGADA)

    def test_empleado_no_ve_compras_reportes_ni_borra(self):
        self.vender([(self.bc, "1", "")])
        for url in [reverse("compra_list"), reverse("proveedor_list"), reverse("reportes"),
                    reverse("producto_update", args=[self.bc.pk]), reverse("cliente_baja", args=[self.cliente.pk]),
                    reverse("venta_anular", args=[Venta.objects.get().pk]),
                    reverse("producto_movimientos", args=[self.bidon.pk])]:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_empleado_no_ve_botones_ni_menu_restringidos(self):
        resp = self.client.get(reverse("cliente_list"))
        self.assertContains(resp, "Editar")
        for texto in ["Borrar", "Reportes", "Compras", "Proveedores"]:
            self.assertNotContains(resp, texto)

    def test_dueno_ve_todo(self):
        dueno = User.objects.create_user("dueno", password="x")
        dueno.groups.add(Group.objects.get(name="Dueño"))
        self.client.force_login(dueno)
        for nombre in ["reportes", "compra_list", "proveedor_list"]:
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)


class StockNuncaNegativoTests(BaseTest):
    """El stock no puede quedar negativo por ningún camino."""

    def comprar(self, cantidad=100, total="70000", producto=None):
        return self.client.post(reverse("compra_create"), {
            "proveedor": self.proveedor.pk, "fecha": "2026-11-01",
            "producto": (producto or self.bidon).pk, "cantidad": cantidad, "total": total})

    def editar_compra(self, compra, cantidad, producto=None):
        return self.client.post(reverse("compra_update", args=[compra.pk]), {
            "proveedor": self.proveedor.pk, "fecha": "2026-11-01",
            "producto": (producto or self.bidon).pk, "cantidad": cantidad, "total": "7000"})

    def test_no_se_anula_una_compra_ya_vendida(self):
        self.comprar(100)                      # stock 110
        self.vender([(self.bc, "105", "")])    # stock 5
        resp = self.client.post(reverse("compra_anular", args=[Compra.objects.get().pk]),
                                {"motivo": "Error de carga"}, follow=True)
        self.assertContains(resp, "parte de esta compra ya se vendió")
        self.assertEqual(self.stock(), 5)
        self.assertFalse(Compra.objects.get().anulada)  # la transacción se deshizo entera

    def test_no_se_achica_una_compra_por_debajo_de_lo_vendido(self):
        self.comprar(100)
        self.vender([(self.bc, "105", "")])
        resp = self.editar_compra(Compra.objects.get(), 10)
        self.assertContains(resp, "parte de esta compra ya se vendió")
        self.assertEqual(self.stock(), 5)
        self.assertEqual(Compra.objects.get().cantidad, 100)  # no se guardó el cambio

    def test_agrandar_una_compra_con_poco_stock_mueve_solo_la_diferencia(self):
        self.comprar(100)
        self.vender([(self.bc, "105", "")])    # quedan 5: restar 100 primero fallaría
        self.editar_compra(Compra.objects.get(), 120)
        self.assertEqual(self.stock(), 25)

    def test_cambiar_el_producto_de_una_compra_mueve_el_stock_entre_ambos(self):
        botella = Producto.objects.create(nombre="Botella 1 L")
        self.comprar(50, producto=botella)
        self.editar_compra(Compra.objects.get(), 50, producto=self.bidon)
        botella.refresh_from_db()
        self.assertEqual((botella.stock, self.stock()), (0, 60))

    def test_producto_no_acepta_stock_negativo(self):
        resp = self.client.post(reverse("producto_update", args=[self.bidon.pk]),
                                {"nombre": "Bidón 5 L", "stock": "-50", "stock_minimo": "5"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.stock(), 10)

    def test_el_modelo_no_resta_mas_de_lo_que_hay(self):
        # Simula dos ventas a la vez: la segunda llega cuando ya no alcanza.
        with self.assertRaises(StockInsuficiente):
            self.bc.mover_stock(-11, MovimientoStock.VENTA)
        self.assertEqual(self.stock(), 10)

    def test_la_base_de_datos_rechaza_stock_negativo(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Producto.objects.filter(pk=self.bidon.pk).update(stock=-1)

    def test_venta_sin_stock_al_guardar_no_deja_nada_a_medias(self):
        # El formulario validó con stock 10, pero antes de guardar otro vendió 8.
        from unittest import mock
        original = Producto.mover_stock

        def otro_vendio_antes(producto, cantidad, *args, **kwargs):
            Producto.objects.filter(pk=self.bidon.pk).update(stock=2)
            return original(producto, cantidad, *args, **kwargs)

        with mock.patch.object(Producto, "mover_stock", otro_vendio_antes):
            resp = self.vender([(self.bc, "5", "")])
        self.assertContains(resp, "No hay stock suficiente de Bidón 5 L")
        self.assertEqual(Venta.objects.count(), 0)  # la transacción se deshizo entera

    def test_pasar_a_tomar_stock_de_otro_no_borra_unidades_en_silencio(self):
        botella = Producto.objects.create(nombre="Botella 1 L", stock=30)
        resp = self.client.post(reverse("producto_update", args=[botella.pk]),
                                {"nombre": "Botella 1 L", "stock": "30", "stock_minimo": "0", "stock_de": self.bidon.pk})
        self.assertContains(resp, "no lleva stock propio")
        botella.refresh_from_db()
        self.assertEqual((botella.stock, botella.stock_de), (30, None))

    def test_no_se_cambia_de_donde_descuenta_un_producto_con_ventas(self):
        self.vender([(self.bc, "1", "")])
        otro = Producto.objects.create(nombre="Bidón 10 L", stock=5)
        resp = self.client.post(reverse("producto_update", args=[self.bc.pk]),
                                {"nombre": "Bidón color", "codigo": "bc", "precio_venta": "2000",
                                 "stock": "0", "stock_minimo": "0", "stock_de": otro.pk})
        self.assertContains(resp, "ya tiene compras o ventas")


class ValidacionesTests(BaseTest):
    def test_venta_con_precio_negativo_o_cero(self):
        for precio in ["-500", "0"]:
            resp = self.vender([(self.bc, "1", precio)])
            self.assertEqual(resp.status_code, 200, precio)
        self.assertEqual((Venta.objects.count(), self.stock()), (0, 10))

    def test_venta_y_compra_con_fecha_futura(self):
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertContains(self.vender([(self.bc, "1", "")], fecha=manana), "posterior a hoy")
        resp = self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": manana,
                                                           "producto": self.bidon.pk, "cantidad": 1, "total": "700"})
        self.assertContains(resp, "posterior a hoy")
        self.assertEqual((Venta.objects.count(), Compra.objects.count()), (0, 0))

    def test_compra_con_total_cero_o_negativo(self):
        for total in ["0", "-1"]:
            self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                        "producto": self.bidon.pk, "cantidad": 1, "total": total})
        self.assertEqual((Compra.objects.count(), self.stock()), (0, 10))

    def test_cobro_no_puede_ser_anterior_a_la_entrega_ni_futuro(self):
        self.vender([(self.bc, "1", "")])
        venta = Venta.objects.get()
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        for fecha, error in [("2020-01-01", "anterior a la entrega"), (manana, "posterior a hoy")]:
            self.assertContains(self.pagar("2000", venta=venta, fecha=fecha), error)
        self.assertFalse(Pago.objects.exists())

    def test_no_se_cobra_dos_veces(self):
        self.vender([(self.bc, "1", "")])
        venta = Venta.objects.get()
        self.pagar("2000", venta=venta)
        resp = self.client.get(reverse("venta_cobrar", args=[venta.pk]), follow=True)
        self.assertContains(resp, "ya está paga")

    def test_despues_de_cobrar_no_redirige_a_otro_sitio(self):
        self.vender([(self.bc, "1", "")])
        resp = self.pagar("2000", venta=Venta.objects.get(), volver="https://sitio-falso.com")
        self.assertEqual(resp["Location"], reverse("cliente_detalle", args=[self.cliente.pk]))

    def test_nombre_repetido_sin_importar_mayusculas(self):
        resp = self.client.post(reverse("cliente_create"), {"nombre": "lubricentro colón", "tipo": "LUBRICENTRO"})
        self.assertContains(resp, "Ya existe")
        self.assertEqual(Cliente.objects.count(), 1)

    def test_editar_un_cliente_no_choca_con_su_propio_nombre(self):
        resp = self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                                {"nombre": "Lubricentro Colón", "tipo": "LUBRICENTRO", "telefono": "381 455-6677"})
        self.assertEqual(resp.status_code, 302)

    def test_telefono_con_letras(self):
        resp = self.client.post(reverse("cliente_create"), {"nombre": "Nuevo", "tipo": "OTRO", "telefono": "llamar al fijo"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Cliente.objects.filter(nombre="Nuevo").exists())

    def test_compras_y_ventas_son_de_solo_lectura_en_el_admin(self):
        for url in ["/admin/taller/compra/add/", "/admin/taller/venta/add/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)


class HistorialStockTests(BaseTest):
    """Cada cambio de stock deja un movimiento, y la suma de los movimientos da el stock."""

    def comprar(self, cantidad=100):
        self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                    "producto": self.bidon.pk, "cantidad": cantidad, "total": "70000"})

    def movimientos(self):
        return list(MovimientoStock.objects.filter(producto=self.bidon).order_by("id")
                    .values_list("tipo", "cantidad", "stock_resultante"))

    def assertHistorialCuadra(self):
        suma = sum(m.cantidad for m in MovimientoStock.objects.filter(producto=self.bidon))
        self.assertEqual(suma, self.stock())

    def test_cada_operacion_deja_su_movimiento(self):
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
        self.vender([(self.bc, "3", "")])
        m = MovimientoStock.objects.get(tipo=MovimientoStock.VENTA)
        self.assertEqual((m.usuario, m.venta, m.producto), (self.admin, Venta.objects.get(), self.bidon))
        self.assertIn("Lubricentro Colón", m.detalle)

    def test_ajuste_manual_queda_registrado(self):
        self.client.post(reverse("producto_update", args=[self.bidon.pk]),
                         {"nombre": "Bidón 5 L", "stock": "7", "stock_minimo": "5"})
        ultimo = MovimientoStock.objects.filter(producto=self.bidon).first()   # orden: más nuevo primero
        self.assertEqual((ultimo.tipo, ultimo.cantidad, self.stock()), ("AJUSTE", -3, 7))
        self.assertHistorialCuadra()

    def test_alta_de_producto_con_stock_inicial(self):
        self.client.post(reverse("producto_create"), {"nombre": "Botella 1 L", "stock": "40", "stock_minimo": "0"})
        botella = Producto.objects.get(nombre="Botella 1 L")
        self.assertEqual((botella.stock, botella.movimientos.get().tipo), (40, "INICIAL"))

    def test_una_venta_fallida_no_deja_movimientos(self):
        antes = MovimientoStock.objects.count()
        self.vender([(self.bc, "50", "")])  # no hay stock
        self.assertEqual(MovimientoStock.objects.count(), antes)

    def test_pantalla_de_movimientos(self):
        self.vender([(self.bc, "3", "")])
        # Desde el bc se ve el historial del bidón 5 L, que es el que lleva el stock.
        resp = self.client.get(reverse("producto_movimientos", args=[self.bc.pk]))
        self.assertContains(resp, "Movimientos · Bidón 5 L")
        self.assertContains(resp, "Venta #")

    def test_verificar_stock_detecta_cambios_por_fuera_de_la_app(self):
        call_command("verificar_stock", stdout=StringIO())   # todo cuadra: no lanza error
        Producto.objects.filter(pk=self.bidon.pk).update(stock=99)  # como si lo cambiaran en DBeaver
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("verificar_stock", stdout=StringIO())



class AnulacionTests(BaseTest):
    def anular(self, venta, motivo="Devolvió los bidones"):
        return self.client.post(reverse("venta_anular", args=[venta.pk]), {"motivo": motivo})

    def test_anulada_no_cuenta_en_deuda_ni_reportes(self):
        self.vender([(self.bc, "2", "")])            # $ 4.000 en deuda
        self.anular(Venta.objects.get())
        self.assertEqual(self.client.get(reverse("inicio")).context["deuda_total"], Decimal("0.00"))
        reporte = self.client.get(reverse("reportes")).context
        self.assertEqual((reporte["entregado"], reporte["deuda"]), (Decimal("0.00"), Decimal("0.00")))
        cuenta = self.client.get(reverse("cliente_detalle", args=[self.cliente.pk])).context
        self.assertEqual(cuenta["deuda"], Decimal("0.00"))

    def test_motivo_obligatorio(self):
        self.vender([(self.bc, "2", "")])
        resp = self.anular(Venta.objects.get(), motivo="")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Venta.objects.get().anulada)
        self.assertEqual(self.stock(), 8)

    def test_no_se_anula_dos_veces(self):
        self.vender([(self.bc, "2", "")])
        venta = Venta.objects.get()
        self.anular(venta)
        self.anular(venta)  # el segundo intento no devuelve stock de nuevo
        self.assertEqual(self.stock(), 10)
        self.assertEqual(MovimientoStock.objects.filter(tipo="ANULACION").count(), 1)

    def test_anulada_no_se_puede_cobrar(self):
        self.vender([(self.bc, "2", "")])
        venta = Venta.objects.get()
        self.anular(venta)
        self.assertContains(self.client.get(reverse("venta_cobrar", args=[venta.pk]), follow=True), "está anulada")
        self.pagar("4000", venta=venta)  # una venta anulada no se ofrece para aplicar pagos
        self.assertFalse(Pago.objects.exists())

    def test_filtro_anuladas_y_remito(self):
        self.vender([(self.bc, "2", "")])
        self.vender([(self.ba, "1", "")])
        anulada = Venta.objects.get(items__producto=self.bc)
        self.anular(anulada, motivo="Cliente equivocado")
        lista = self.client.get(reverse("venta_list"), {"estado": "anuladas"}).context["object_list"]
        self.assertEqual(list(lista), [anulada])
        deuda = self.client.get(reverse("venta_list"), {"estado": "deuda"}).context["object_list"]
        self.assertNotIn(anulada, deuda)
        self.assertContains(self.client.get(reverse("venta_remito", args=[anulada.pk])), "Cliente equivocado")


class ConfiguracionTests(TestCase):
    def test_produccion_exige_clave_secreta(self):
        """Con DEBUG apagado y sin DJANGO_SECRET_KEY, la app no arranca (en vez de usar la de desarrollo)."""
        import os, subprocess, sys
        # Vacía (y no ausente): así tampoco la toma del .env, que solo completa lo que falta.
        entorno = {**os.environ, "DJANGO_SECRET_KEY": "", "DJANGO_DEBUG": "0"}
        r = subprocess.run([sys.executable, "manage.py", "check"], env=entorno, capture_output=True, text=True,
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", r.stderr)


class SoloPostgresTests(TestCase):
    def test_sin_datos_de_la_base_no_arranca_y_dice_que_falta(self):
        """El sistema usa solo PostgreSQL: sin conexión configurada no cae en otra base, avisa."""
        import os, subprocess, sys
        entorno = {**os.environ, "DB_NAME": "", "DB_PASSWORD": ""}
        r = subprocess.run([sys.executable, "manage.py", "check"], env=entorno, capture_output=True, text=True,
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Faltan DB_NAME, DB_PASSWORD", r.stderr)

    def test_la_base_es_postgresql(self):
        from django.db import connection
        self.assertEqual(connection.vendor, "postgresql")


class BajasLogicasTests(BaseTest):
    """Nada del negocio se borra: clientes, proveedores y productos se dan de baja."""

    def dar_de_baja(self, nombre_url, objeto, motivo="Ya no se usa"):
        return self.client.post(reverse(nombre_url, args=[objeto.pk]), {"motivo": motivo})

    def test_baja_guarda_usuario_fecha_y_motivo(self):
        self.dar_de_baja("proveedor_baja", self.proveedor, "Cerró la fábrica")
        self.proveedor.refresh_from_db()
        self.assertEqual((self.proveedor.activo, self.proveedor.baja_por, self.proveedor.motivo_baja),
                         (False, self.admin, "Cerró la fábrica"))
        self.assertIsNotNone(self.proveedor.fecha_baja)

    def test_motivo_obligatorio(self):
        resp = self.dar_de_baja("cliente_baja", self.cliente, motivo="")
        self.assertEqual(resp.status_code, 200)
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.activo)

    def test_dado_de_baja_sale_del_listado_y_aparece_en_ver_bajas(self):
        self.dar_de_baja("cliente_baja", self.cliente)
        self.assertNotIn(self.cliente, self.client.get(reverse("cliente_list")).context["object_list"])
        resp = self.client.get(reverse("cliente_list"), {"bajas": "1"})
        self.assertContains(resp, "Lubricentro Colón")
        self.assertContains(resp, "Reactivar")

    def test_cliente_dado_de_baja_no_se_puede_elegir_para_vender(self):
        self.dar_de_baja("cliente_baja", self.cliente)
        resp = self.vender([(self.bc, "1", "")])
        self.assertEqual(resp.status_code, 200)   # el formulario rechaza ese cliente
        self.assertEqual(Venta.objects.count(), 0)

    def test_producto_dado_de_baja_no_se_vende_ni_se_compra(self):
        self.dar_de_baja("producto_baja", self.bc)
        self.vender([(self.bc, "1", "")])
        self.assertEqual(Venta.objects.count(), 0)
        self.dar_de_baja("producto_baja", self.ba)
        self.dar_de_baja("producto_baja", self.bidon)
        self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                    "producto": self.bidon.pk, "cantidad": 5, "total": "3500"})
        self.assertEqual(Compra.objects.count(), 0)

    def test_no_se_da_de_baja_un_producto_con_variantes_activas(self):
        resp = self.client.get(reverse("producto_baja", args=[self.bidon.pk]), follow=True)
        self.assertContains(resp, "primero dá de baja Bidón color y Bidón de agua")
        self.bidon.refresh_from_db()
        self.assertTrue(self.bidon.activo)

    def test_reactivar(self):
        self.dar_de_baja("cliente_baja", self.cliente)
        self.client.post(reverse("cliente_reactivar", args=[self.cliente.pk]))
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.activo)
        self.assertEqual(self.cliente.motivo_baja, "")

    def test_no_se_crea_otro_con_el_nombre_de_uno_dado_de_baja(self):
        self.dar_de_baja("cliente_baja", self.cliente)
        resp = self.client.post(reverse("cliente_create"), {"nombre": "Lubricentro Colón", "tipo": "LUBRICENTRO"})
        self.assertContains(resp, "dado de baja")

    def test_deuda_de_cliente_dado_de_baja_sigue_en_el_panel(self):
        self.vender([(self.bc, "2", "")])
        self.dar_de_baja("cliente_baja", self.cliente)
        self.assertEqual(self.client.get(reverse("inicio")).context["deuda_total"], Decimal("4000.00"))

    def test_compra_anulada_no_suma_en_comprado(self):
        self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                    "producto": self.bidon.pk, "cantidad": 5, "total": "3500"})
        self.client.post(reverse("compra_anular", args=[Compra.objects.get().pk]), {"motivo": "Factura duplicada"})
        self.assertEqual(self.client.get(reverse("reportes")).context["comprado"], Decimal("0.00"))
        self.assertEqual(self.client.get(reverse("compra_update", args=[Compra.objects.get().pk])).status_code, 404)

    def test_el_empleado_no_puede_dar_de_baja(self):
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.dar_de_baja("cliente_baja", self.cliente).status_code, 403)

    def test_en_el_admin_no_se_puede_borrar_nada(self):
        for url in [f"/admin/taller/cliente/{self.cliente.pk}/delete/", f"/admin/auth/user/{self.admin.pk}/delete/",
                    f"/admin/taller/producto/{self.bidon.pk}/delete/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)


class BasesDelSistemaTests(TestCase):
    """Hace cumplir las reglas de BASES_DEL_SISTEMA.md: si alguien agrega un modelo
    o un admin que las rompe, este test falla."""

    def test_ningun_admin_permite_borrar(self):
        from django.contrib import admin
        from django.test import RequestFactory
        pedido = RequestFactory().get("/admin/")
        pedido.user = User.objects.create_superuser("root", "", "x")
        self.assertNotIn("delete_selected", admin.site._actions)
        for modelo, model_admin in admin.site._registry.items():
            with self.subTest(modelo=modelo.__name__):
                self.assertFalse(model_admin.has_delete_permission(pedido))

    def test_admin_no_modifica_stock(self):
        from django.contrib import admin
        from django.test import RequestFactory
        pedido = RequestFactory().get("/admin/")
        pedido.user = User.objects.create_superuser("root", "", "x")
        for modelo in (Venta, Compra, MovimientoStock):
            with self.subTest(modelo=modelo.__name__):
                self.assertFalse(admin.site._registry[modelo].has_change_permission(pedido))
        self.assertIn("stock", admin.site._registry[Producto].readonly_fields)

    def test_todo_modelo_tiene_baja_logica_o_anulacion(self):
        from django.apps import apps
        from .models import BajaLogica
        # Los renglones y el historial no se dan de baja solos: dependen de su venta o producto.
        # La auditoría solo se agrega: no se edita, ni se anula, ni se borra.
        # Los precios por cliente son configuración: se editan (vacío = lista), nunca se borran.
        dependientes = {"VentaItem", "MovimientoStock", "Auditoria", "PrecioCliente"}
        for modelo in apps.get_app_config("taller").get_models():
            if modelo.__name__ in dependientes:
                continue
            with self.subTest(modelo=modelo.__name__):
                campos = {f.name for f in modelo._meta.get_fields()}
                self.assertTrue(issubclass(modelo, BajaLogica) or "anulada_el" in campos,
                                f"{modelo.__name__} necesita baja lógica (heredar de BajaLogica) o anulación")



class PagosParcialesTests(BaseTest):
    """Un pago puede cubrir parte de una venta, varias ventas, o dejar saldo a favor."""

    def setUp(self):
        super().setUp()
        hace = lambda dias: (timezone.localdate() - timedelta(days=dias)).isoformat()
        self.vender([(self.bc, "2", "")], fecha=hace(10))   # $ 4.000, la más vieja
        self.vender([(self.bc, "3", "")], fecha=hace(5))    # $ 6.000
        self.vieja, self.nueva = Venta.objects.order_by("fecha")

    def test_pago_parcial(self):
        self.pagar("1500")
        self.assertEqual((self.estado(self.vieja).estado, self.estado(self.vieja).saldo), (cc.PARCIAL, Decimal("2500")))
        self.assertEqual(self.estado(self.nueva).estado, cc.PENDIENTE)
        self.assertEqual(cc.cuenta_de(self.cliente).deuda, Decimal("8500"))

    def test_un_pago_cubre_varias_ventas_de_la_mas_vieja_a_la_mas_nueva(self):
        self.pagar("5000")  # cubre los 4.000 de la vieja y 1.000 de la nueva
        self.assertEqual(self.estado(self.vieja).estado, cc.PAGADA)
        self.assertEqual(self.estado(self.nueva).saldo, Decimal("5000"))

    def test_pago_dirigido_a_una_venta_la_cubre_primero(self):
        self.pagar("6000", venta=self.nueva)
        self.assertEqual(self.estado(self.nueva).estado, cc.PAGADA)
        self.assertEqual(self.estado(self.vieja).estado, cc.PENDIENTE)

    def test_lo_que_sobra_queda_a_favor_y_cubre_la_proxima_venta(self):
        self.pagar("12000")
        self.assertEqual(cc.cuenta_de(self.cliente).a_favor, Decimal("2000"))
        self.vender([(self.bc, "1", "")])  # $ 2.000: la cubre el saldo a favor
        self.assertEqual(self.estado(Venta.objects.latest("fecha")).estado, cc.PAGADA)
        self.assertEqual(cc.cuenta_de(self.cliente).saldo, Decimal("0"))

    def test_anular_pago_vuelve_la_deuda_sin_borrarlo(self):
        self.pagar("4000")
        pago = Pago.objects.get()
        self.client.post(reverse("pago_anular", args=[pago.pk]), {"motivo": "Rebotó la transferencia"})
        pago.refresh_from_db()
        self.assertTrue(pago.anulada)
        self.assertEqual(cc.cuenta_de(self.cliente).deuda, Decimal("10000"))

    def test_anular_una_venta_pagada_deja_la_plata_a_favor(self):
        self.pagar("4000", venta=self.vieja)
        self.client.post(reverse("venta_anular", args=[self.vieja.pk]), {"motivo": "Devolvió todo"})
        # Los 4.000 ya no tienen esa venta: pasan a cubrir la otra.
        self.assertEqual(self.estado(self.nueva).saldo, Decimal("2000"))

    def test_pago_cero_negativo_o_de_otro_cliente(self):
        otro = Cliente.objects.create(nombre="Otro")
        for monto in ["0", "-5"]:
            self.pagar(monto)
        self.assertContains(self.pagar("100", venta=self.vieja, cliente=otro), "no de Otro")
        self.assertFalse(Pago.objects.exists())

    def test_cuenta_corriente_y_reportes(self):
        self.pagar("5000")
        resp = self.client.get(reverse("cliente_detalle", args=[self.cliente.pk]))
        self.assertEqual((resp.context["deuda"], resp.context["cobrado"]), (Decimal("5000.00"), Decimal("5000.00")))
        self.assertEqual(resp.context["movimientos"][0]["saldo"], Decimal("5000"))  # lo más nuevo arriba
        resp = self.client.get(reverse("reportes"))
        self.assertEqual((resp.context["cobrado"], resp.context["deuda"]), (Decimal("5000.00"), Decimal("5000.00")))

    def test_filtros_del_listado_de_ventas(self):
        self.pagar("4000")
        con_saldo = self.client.get(reverse("venta_list") + "?estado=deuda").context["object_list"]
        pagadas = self.client.get(reverse("venta_list") + "?estado=pagadas").context["object_list"]
        self.assertEqual(([v.pk for v in con_saldo], [v.pk for v in pagadas]), ([self.nueva.pk], [self.vieja.pk]))


class LimiteCreditoTests(BaseTest):
    def setUp(self):
        super().setUp()
        call_command("crear_roles", stdout=StringIO())
        self.cliente.limite_credito = Decimal("5000")
        self.cliente.save()
        self.empleado = User.objects.create_user("empleado", password="x")
        self.empleado.groups.add(Group.objects.get(name="Empleado"))
        self.dueno = User.objects.create_user("dueno", password="x")
        self.dueno.groups.add(Group.objects.get(name="Dueño"))

    def test_empleado_no_puede_pasar_el_limite(self):
        self.client.force_login(self.empleado)
        self.vender([(self.bc, "2", "")])  # $ 4.000: entra
        resp = self.vender([(self.bc, "1", "")])  # llegaría a $ 6.000
        self.assertContains(resp, "su límite de crédito es $ 5.000,00")
        self.assertEqual(Venta.objects.count(), 1)

    def test_cobrada_en_el_momento_no_cuenta_para_el_limite(self):
        self.client.force_login(self.empleado)
        self.vender([(self.bc, "4", "")], cobrada=True)
        self.assertEqual(Venta.objects.count(), 1)

    def test_dueno_puede_autorizar_y_queda_auditado(self):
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
        self.client.force_login(self.empleado)
        resp = self.client.get(reverse("cliente_update", args=[self.cliente.pk]))
        self.assertNotIn("limite_credito", resp.context["form"].fields)
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", "limite_credito": "999999"})
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.limite_credito, Decimal("5000"))


class AuditoriaTests(BaseTest):
    def test_registra_login_venta_pago_y_baja_con_ip(self):
        self.client.logout()
        desde = Auditoria.objects.order_by("-id").values_list("id", flat=True).first()
        self.client.post(reverse("login"), {"username": "admin", "password": "mal"})
        self.client.post(reverse("login"), {"username": "admin", "password": "admin1234"})
        self.vender([(self.bc, "1", "")])
        self.pagar("2000")
        self.client.post(reverse("cliente_baja", args=[self.cliente.pk]), {"motivo": "Cerró el local"})
        acciones = list(Auditoria.objects.filter(id__gt=desde).order_by("id").values_list("accion", flat=True))
        self.assertEqual(acciones, ["LOGIN_FALLIDO", "LOGIN", "NUEVA_VENTA", "NUEVO_PAGO", "BAJA"])
        self.assertEqual(Auditoria.objects.filter(accion="LOGIN").latest("id").ip, "127.0.0.1")
        self.assertNotIn("mal", Auditoria.objects.get(accion="LOGIN_FALLIDO").detalle)  # nunca la contraseña

    def test_solo_el_dueno_ve_la_auditoria_y_nadie_la_edita(self):
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.client.get(reverse("auditoria_list")).status_code, 403)
        dueno = Group.objects.get(name="Dueño")
        self.assertEqual(sorted(p.codename for p in dueno.permissions.filter(content_type__model="auditoria")),
                         ["view_auditoria"])  # no existen add/change/delete


class UsuariosTests(BaseTest):
    def setUp(self):
        super().setUp()
        call_command("crear_roles", stdout=StringIO())
        self.empleado_rol = Group.objects.get(name="Empleado")

    def test_admin_crea_usuario_con_rol_pero_nunca_otro_admin(self):
        resp = self.client.post(reverse("usuario_create"), {
            "username": "juan", "password1": "Bidones.2026!", "password2": "Bidones.2026!",
            "rol": self.empleado_rol.pk, "is_superuser": "on", "is_staff": "on"})
        self.assertRedirects(resp, reverse("usuario_list"))
        juan = User.objects.get(username="juan")
        self.assertEqual((juan.is_superuser, juan.is_staff), (False, False))
        self.assertEqual(list(juan.groups.values_list("name", flat=True)), ["Empleado"])
        self.assertTrue(Auditoria.objects.filter(accion="USUARIO_ALTA").exists())

    def test_solo_el_administrador_gestiona_usuarios(self):
        dueno = User.objects.create_user("dueno", password="x")
        dueno.groups.add(Group.objects.get(name="Dueño"))
        self.client.force_login(dueno)
        self.assertEqual(self.client.get(reverse("usuario_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("usuario_create")).status_code, 403)

    def test_administradores_no_se_editan_ni_desactivan_desde_la_app(self):
        otro_admin = User.objects.create_superuser("root", "", "x")
        for nombre in ["usuario_update", "usuario_clave", "usuario_baja"]:
            self.assertEqual(self.client.get(reverse(nombre, args=[otro_admin.pk])).status_code, 404)

    def test_desactivar_no_borra_y_no_deja_entrar(self):
        juan = User.objects.create_user("juan", password="Bidones.2026!")
        self.client.post(reverse("usuario_baja", args=[juan.pk]), {"motivo": "Ya no trabaja"})
        juan.refresh_from_db()
        self.assertFalse(juan.is_active)
        self.client.logout()
        self.assertFalse(self.client.login(username="juan", password="Bidones.2026!"))

    def test_cambiar_clave(self):
        juan = User.objects.create_user("juan", password="vieja.clave.1")
        self.client.post(reverse("usuario_clave", args=[juan.pk]),
                         {"new_password1": "Nueva.clave.2026", "new_password2": "Nueva.clave.2026"})
        juan.refresh_from_db()
        self.assertTrue(juan.check_password("Nueva.clave.2026"))


class CargarDemoTests(TestCase):
    def test_cargar_demo_no_crea_administrador(self):
        call_command("cargar_demo", stdout=StringIO())
        self.assertFalse(User.objects.filter(is_superuser=True).exists())
        self.assertTrue(User.objects.filter(username="dueno", is_superuser=False).exists())

    def test_el_excel_trae_los_precios_especiales(self):
        call_command("cargar_demo", stdout=StringIO())
        mema = Cliente.objects.get(nombre="Mema")
        self.assertEqual(mema.precio_de(Producto.objects.get(codigo="bc")), Decimal("1500"))


class PaginacionTests(BaseTest):
    def test_el_paginado_conserva_todos_los_filtros(self):
        for i in range(20):
            Cliente.objects.create(nombre=f"Cliente {i:02d}")
        resp = self.client.get(reverse("cliente_list") + "?q=Cliente&otro=x")
        self.assertContains(resp, "?q=Cliente&amp;otro=x&amp;page=2")


class PantallasTests(TestCase):
    """Prueba de humo: con los datos del Excel cargados, todas las pantallas abren sin error."""

    def test_todas_las_pantallas_abren(self):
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


class SeguridadLoginTests(TestCase):
    def setUp(self):
        User.objects.create_user("papa", password="Bidones.2026!")

    def intentar(self, clave, ip="127.0.0.1"):
        return self.client.post(reverse("login"), {"username": "papa", "password": clave}, REMOTE_ADDR=ip)

    def test_bloquea_despues_de_varios_intentos_fallidos(self):
        from .seguridad import INTENTOS_MAX
        for _ in range(INTENTOS_MAX):
            self.assertContains(self.intentar("mal"), "Usuario o contraseña incorrectos")
        resp = self.intentar("Bidones.2026!")  # aunque ahora la ponga bien, está bloqueado
        self.assertContains(resp, "Demasiados intentos fallidos")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(Auditoria.objects.filter(accion="LOGIN_BLOQUEADO").exists())

    def test_el_bloqueo_es_solo_desde_esa_ip(self):
        from .seguridad import INTENTOS_MAX
        for _ in range(INTENTOS_MAX):
            self.intentar("mal", ip="10.0.0.66")
        self.assertRedirects(self.intentar("Bidones.2026!", ip="10.0.0.1"), reverse("inicio"))

    def test_sesion_vence_por_inactividad(self):
        from django.conf import settings
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)
        self.assertLessEqual(settings.SESSION_COOKIE_AGE, 8 * 3600)

    def test_contrasenas_debiles_rechazadas(self):
        admin = User.objects.create_superuser("root", "", "x")
        self.client.force_login(admin)
        call_command("crear_roles", stdout=StringIO())
        for clave in ["12345678", "corta1", "password"]:
            resp = self.client.post(reverse("usuario_create"), {"username": "nuevo", "password1": clave, "password2": clave,
                                                                "rol": Group.objects.get(name="Empleado").pk})
            self.assertEqual(resp.status_code, 200, clave)
        self.assertFalse(User.objects.filter(username="nuevo").exists())


class WhatsAppTests(BaseTest):
    def test_numero_argentino_a_formato_whatsapp(self):
        from .whatsapp import numero_whatsapp
        self.assertEqual(numero_whatsapp("11 2345-6789"), "5491123456789")
        self.assertEqual(numero_whatsapp("011 2345-6789"), "5491123456789")
        self.assertEqual(numero_whatsapp("+54 9 351 555-1234"), "5493515551234")
        self.assertEqual(numero_whatsapp(""), "")

    def test_cuenta_y_remito_tienen_link_de_whatsapp_con_el_mensaje(self):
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
        from .whatsapp import token_cliente
        self.vender([(self.bc, "2", "")])
        token = token_cliente(self.cliente)
        self.client.logout()
        resp = self.client.get(reverse("estado_publico", args=[token]))
        self.assertContains(resp, "Total a pagar")
        self.assertContains(resp, "4.000,00")
        self.assertContains(resp, "noindex")
        self.assertNotContains(resp, "admin")  # no muestra usuarios internos

    def test_link_alterado_vencido_o_de_cliente_dado_de_baja_no_funciona(self):
        from unittest import mock
        from .whatsapp import token_cliente
        token = token_cliente(self.cliente)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("estado_publico", args=[token[:-2] + "xx"])).status_code, 404)
        import time
        dentro_de_un_anio = time.time() + 365 * 24 * 3600
        with mock.patch("time.time", return_value=dentro_de_un_anio):
            self.assertEqual(self.client.get(reverse("estado_publico", args=[token])).status_code, 404)
        self.cliente.dar_de_baja(self.admin, "Cerró")
        self.assertEqual(self.client.get(reverse("estado_publico", args=[token])).status_code, 404)


class ExcelTests(BaseTest):
    def setUp(self):
        super().setUp()
        hace = lambda dias: (timezone.localdate() - timedelta(days=dias)).isoformat()
        self.vender([(self.bc, "2", "")], fecha=hace(40))
        self.vender([(self.ba, "1", "")], fecha=hace(1))

    def leer(self, resp):
        from io import BytesIO
        from openpyxl import load_workbook
        self.assertEqual(resp["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return load_workbook(BytesIO(resp.content)).active

    def test_exporta_todo_lo_filtrado_con_importes_como_numeros(self):
        hoja = self.leer(self.client.get(reverse("venta_list") + "?formato=xlsx"))
        self.assertEqual(hoja["A1"].value, "N°")
        self.assertEqual(hoja.max_row, 3)  # encabezado + 2 ventas
        totales = sorted(hoja.cell(row=r, column=6).value for r in (2, 3))
        self.assertEqual(totales, [1800, 4000])  # números, no texto: se pueden sumar en Excel
        self.assertTrue(Auditoria.objects.filter(accion="EXPORTAR").exists())

    def test_filtro_por_fechas(self):
        desde = (timezone.localdate() - timedelta(days=7)).isoformat()
        resp = self.client.get(reverse("venta_list") + f"?desde={desde}")
        self.assertEqual(len(resp.context["object_list"]), 1)
        hoja = self.leer(self.client.get(reverse("venta_list") + f"?desde={desde}&formato=xlsx"))
        self.assertEqual(hoja.max_row, 2)

    def test_cuenta_corriente_a_excel(self):
        hoja = self.leer(self.client.get(reverse("cliente_detalle", args=[self.cliente.pk]) + "?formato=xlsx"))
        self.assertEqual(hoja.cell(row=hoja.max_row, column=5).value, 5800)  # saldo final

    def test_el_empleado_no_exporta(self):
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.client.get(reverse("venta_list") + "?formato=xlsx").status_code, 403)
        self.assertNotContains(self.client.get(reverse("venta_list")), "formato=xlsx")


class PrecioClienteTests(BaseTest):
    def test_precio_especial_se_usa_al_vender_y_queda_auditado(self):
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", f"precio_{self.bc.pk}": "1500"})
        self.vender([(self.bc, "2", ""), (self.ba, "1", "")])
        self.assertEqual(Venta.objects.get().total, Decimal("4800"))  # 2 x 1500 especial + 1 x 1800 lista
        self.assertTrue(Auditoria.objects.filter(accion="PRECIO_CLIENTE").exists())

    def test_vacio_vuelve_al_precio_de_lista_sin_borrar(self):
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", f"precio_{self.bc.pk}": "1500"})
        self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                         {"nombre": self.cliente.nombre, "tipo": "LUBRICENTRO", f"precio_{self.bc.pk}": ""})
        self.assertEqual(self.cliente.precio_de(self.bc), Decimal("2000"))
        self.assertTrue(self.cliente.precios.filter(producto=self.bc, precio__isnull=True).exists())

    def test_el_empleado_no_ve_los_precios(self):
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        resp = self.client.get(reverse("cliente_update", args=[self.cliente.pk]))
        self.assertFalse(any(n.startswith("precio_") for n in resp.context["form"].fields))


class ResumenTests(BaseTest):
    def test_comando_y_boton_del_panel(self):
        self.vender([(self.bc, "2", "")])
        salida = StringIO()
        call_command("resumen_semanal", stdout=salida)
        self.assertIn("Vendido: $ 4.000,00", salida.getvalue())
        self.assertIn("Lubricentro Colón: $ 4.000,00", salida.getvalue())
        self.assertTrue(self.client.get(reverse("inicio")).context["resumen_whatsapp"].startswith("https://wa.me/"))

    def test_mail(self):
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


class PWATests(TestCase):
    def test_manifest_service_worker_y_pagina_sin_conexion(self):
        import json
        manifest = json.loads(self.client.get("/manifest.webmanifest").content)
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual({i["sizes"] for i in manifest["icons"]}, {"192x192", "512x512"})
        sw = self.client.get("/sw.js")
        self.assertEqual(sw["Content-Type"], "application/javascript")
        self.assertContains(sw, reverse("offline"))
        self.assertContains(self.client.get(reverse("offline")), "Sin conexión")
        self.assertContains(self.client.get(reverse("login")), 'rel="manifest"')
