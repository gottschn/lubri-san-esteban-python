"""Tests: abm y validaciones."""
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from taller.models import (
    Cliente,
    Compra,
    Pago,
    Venta,
)

from .base import BaseTest


class AbmTests(BaseTest):
    """Tests de abm."""
    def test_todas_las_pantallas_cargan(self):
        """Prueba: todas las pantallas cargan."""
        for nombre in ["inicio", "cliente_list", "proveedor_list", "producto_list", "compra_list",
                       "venta_list", "reportes", "cliente_create", "proveedor_create",
                       "producto_create", "compra_create", "venta_create"]:
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)
        self.assertEqual(self.client.get(reverse("cliente_detalle", args=[self.cliente.pk])).status_code, 200)

    def test_alta_modificacion_y_baja_de_cliente(self):
        """Prueba: alta modificacion y baja de cliente."""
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
        """Prueba: nombre de cliente repetido no se guarda."""
        resp = self.client.post(reverse("cliente_create"), {"nombre": "Lubricentro Colón", "tipo": "LUBRICENTRO"})
        self.assertEqual(resp.status_code, 200)  # vuelve a mostrar el formulario con error
        self.assertEqual(Cliente.objects.count(), 1)

    def test_cliente_con_ventas_se_da_de_baja_y_conserva_su_historial(self):
        """Prueba: cliente con ventas se da de baja y conserva su historial."""
        self.vender([(self.bc, "1", "")])
        self.client.post(reverse("cliente_baja", args=[self.cliente.pk]), {"motivo": "Ya no compra"})
        self.cliente.refresh_from_db()
        self.assertFalse(self.cliente.activo)
        self.assertEqual(Venta.objects.get().cliente, self.cliente)  # la venta sigue apuntando a él

    def test_buscador(self):
        """Prueba: buscador."""
        self.assertContains(self.client.get(reverse("cliente_list"), {"q": "colón"}), "Lubricentro Colón")
        self.assertContains(self.client.get(reverse("cliente_list"), {"q": "zzz"}), "No hay clientes")


class ValidacionesTests(BaseTest):
    """Tests de validaciones."""
    def test_venta_con_precio_negativo_o_cero(self):
        """Prueba: venta con precio negativo o cero."""
        for precio in ["-500", "0"]:
            resp = self.vender([(self.bc, "1", precio)])
            self.assertEqual(resp.status_code, 200, precio)
        self.assertEqual((Venta.objects.count(), self.stock()), (0, 10))

    def test_venta_y_compra_con_fecha_futura(self):
        """Prueba: venta y compra con fecha futura."""
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.assertContains(self.vender([(self.bc, "1", "")], fecha=manana), "posterior a hoy")
        resp = self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": manana,
                                                           "producto": self.bidon.pk, "cantidad": 1, "total": "700"})
        self.assertContains(resp, "posterior a hoy")
        self.assertEqual((Venta.objects.count(), Compra.objects.count()), (0, 0))

    def test_compra_con_total_cero_o_negativo(self):
        """Prueba: compra con total cero o negativo."""
        for total in ["0", "-1"]:
            self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                        "producto": self.bidon.pk, "cantidad": 1, "total": total})
        self.assertEqual((Compra.objects.count(), self.stock()), (0, 10))

    def test_cobro_no_puede_ser_anterior_a_la_entrega_ni_futuro(self):
        """Prueba: cobro no puede ser anterior a la entrega ni futuro."""
        self.vender([(self.bc, "1", "")])
        venta = Venta.objects.get()
        manana = (timezone.localdate() + timedelta(days=1)).isoformat()
        for fecha, error in [("2020-01-01", "anterior a la entrega"), (manana, "posterior a hoy")]:
            self.assertContains(self.pagar("2000", venta=venta, fecha=fecha), error)
        self.assertFalse(Pago.objects.exists())

    def test_no_se_cobra_dos_veces(self):
        """Prueba: no se cobra dos veces."""
        self.vender([(self.bc, "1", "")])
        venta = Venta.objects.get()
        self.pagar("2000", venta=venta)
        resp = self.client.get(reverse("venta_cobrar", args=[venta.pk]), follow=True)
        self.assertContains(resp, "ya está paga")

    def test_despues_de_cobrar_no_redirige_a_otro_sitio(self):
        """Prueba: despues de cobrar no redirige a otro sitio."""
        self.vender([(self.bc, "1", "")])
        resp = self.pagar("2000", venta=Venta.objects.get(), volver="https://sitio-falso.com")
        self.assertEqual(resp["Location"], reverse("cliente_detalle", args=[self.cliente.pk]))

    def test_nombre_repetido_sin_importar_mayusculas(self):
        """Prueba: nombre repetido sin importar mayusculas."""
        resp = self.client.post(reverse("cliente_create"), {"nombre": "lubricentro colón", "tipo": "LUBRICENTRO"})
        self.assertContains(resp, "Ya existe")
        self.assertEqual(Cliente.objects.count(), 1)

    def test_editar_un_cliente_no_choca_con_su_propio_nombre(self):
        """Prueba: editar un cliente no choca con su propio nombre."""
        resp = self.client.post(reverse("cliente_update", args=[self.cliente.pk]),
                                {"nombre": "Lubricentro Colón", "tipo": "LUBRICENTRO", "telefono": "381 455-6677"})
        self.assertEqual(resp.status_code, 302)

    def test_telefono_con_letras(self):
        """Prueba: telefono con letras."""
        resp = self.client.post(reverse("cliente_create"), {"nombre": "Nuevo", "tipo": "OTRO", "telefono": "llamar al fijo"})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Cliente.objects.filter(nombre="Nuevo").exists())

    def test_compras_y_ventas_son_de_solo_lectura_en_el_admin(self):
        """Prueba: compras y ventas son de solo lectura en el admin."""
        for url in ["/admin/taller/compra/add/", "/admin/taller/venta/add/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)


class BajasLogicasTests(BaseTest):
    """Nada del negocio se borra: clientes, proveedores y productos se dan de baja."""

    def dar_de_baja(self, nombre_url, objeto, motivo="Ya no se usa"):
        """Da de baja un registro desde la pantalla, con su motivo."""
        return self.client.post(reverse(nombre_url, args=[objeto.pk]), {"motivo": motivo})

    def test_baja_guarda_usuario_fecha_y_motivo(self):
        """Prueba: baja guarda usuario fecha y motivo."""
        self.dar_de_baja("proveedor_baja", self.proveedor, "Cerró la fábrica")
        self.proveedor.refresh_from_db()
        self.assertEqual((self.proveedor.activo, self.proveedor.baja_por, self.proveedor.motivo_baja),
                         (False, self.admin, "Cerró la fábrica"))
        self.assertIsNotNone(self.proveedor.fecha_baja)

    def test_motivo_obligatorio(self):
        """Prueba: motivo obligatorio."""
        resp = self.dar_de_baja("cliente_baja", self.cliente, motivo="")
        self.assertEqual(resp.status_code, 200)
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.activo)

    def test_dado_de_baja_sale_del_listado_y_aparece_en_ver_bajas(self):
        """Prueba: dado de baja sale del listado y aparece en ver bajas."""
        self.dar_de_baja("cliente_baja", self.cliente)
        self.assertNotIn(self.cliente, self.client.get(reverse("cliente_list")).context["object_list"])
        resp = self.client.get(reverse("cliente_list"), {"bajas": "1"})
        self.assertContains(resp, "Lubricentro Colón")
        self.assertContains(resp, "Reactivar")

    def test_cliente_dado_de_baja_no_se_puede_elegir_para_vender(self):
        """Prueba: cliente dado de baja no se puede elegir para vender."""
        self.dar_de_baja("cliente_baja", self.cliente)
        resp = self.vender([(self.bc, "1", "")])
        self.assertEqual(resp.status_code, 200)   # el formulario rechaza ese cliente
        self.assertEqual(Venta.objects.count(), 0)

    def test_producto_dado_de_baja_no_se_vende_ni_se_compra(self):
        """Prueba: producto dado de baja no se vende ni se compra."""
        self.dar_de_baja("producto_baja", self.bc)
        self.vender([(self.bc, "1", "")])
        self.assertEqual(Venta.objects.count(), 0)
        self.dar_de_baja("producto_baja", self.ba)
        self.dar_de_baja("producto_baja", self.bidon)
        self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                    "producto": self.bidon.pk, "cantidad": 5, "total": "3500"})
        self.assertEqual(Compra.objects.count(), 0)

    def test_no_se_da_de_baja_un_producto_con_variantes_activas(self):
        """Prueba: no se da de baja un producto con variantes activas."""
        resp = self.client.get(reverse("producto_baja", args=[self.bidon.pk]), follow=True)
        self.assertContains(resp, "primero dá de baja Bidón color y Bidón de agua")
        self.bidon.refresh_from_db()
        self.assertTrue(self.bidon.activo)

    def test_reactivar(self):
        """Prueba: reactivar."""
        self.dar_de_baja("cliente_baja", self.cliente)
        self.client.post(reverse("cliente_reactivar", args=[self.cliente.pk]))
        self.cliente.refresh_from_db()
        self.assertTrue(self.cliente.activo)
        self.assertEqual(self.cliente.motivo_baja, "")

    def test_no_se_crea_otro_con_el_nombre_de_uno_dado_de_baja(self):
        """Prueba: no se crea otro con el nombre de uno dado de baja."""
        self.dar_de_baja("cliente_baja", self.cliente)
        resp = self.client.post(reverse("cliente_create"), {"nombre": "Lubricentro Colón", "tipo": "LUBRICENTRO"})
        self.assertContains(resp, "dado de baja")

    def test_deuda_de_cliente_dado_de_baja_sigue_en_el_panel(self):
        """Prueba: deuda de cliente dado de baja sigue en el panel."""
        self.vender([(self.bc, "2", "")])
        self.dar_de_baja("cliente_baja", self.cliente)
        self.assertEqual(self.client.get(reverse("inicio")).context["deuda_total"], Decimal("4000.00"))

    def test_compra_anulada_no_suma_en_comprado(self):
        """Prueba: compra anulada no suma en comprado."""
        self.client.post(reverse("compra_create"), {"proveedor": self.proveedor.pk, "fecha": "2026-11-01",
                                                    "producto": self.bidon.pk, "cantidad": 5, "total": "3500"})
        self.client.post(reverse("compra_anular", args=[Compra.objects.get().pk]), {"motivo": "Factura duplicada"})
        self.assertEqual(self.client.get(reverse("reportes")).context["comprado"], Decimal("0.00"))
        self.assertEqual(self.client.get(reverse("compra_update", args=[Compra.objects.get().pk])).status_code, 404)

    def test_el_empleado_no_puede_dar_de_baja(self):
        """Prueba: el empleado no puede dar de baja."""
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.dar_de_baja("cliente_baja", self.cliente).status_code, 403)

    def test_en_el_admin_no_se_puede_borrar_nada(self):
        """Prueba: en el admin no se puede borrar nada."""
        for url in [f"/admin/taller/cliente/{self.cliente.pk}/delete/", f"/admin/auth/user/{self.admin.pk}/delete/",
                    f"/admin/taller/producto/{self.bidon.pk}/delete/"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)


class PaginacionTests(BaseTest):
    """Tests de paginacion."""
    def test_el_paginado_conserva_todos_los_filtros(self):
        """Prueba: el paginado conserva todos los filtros."""
        for i in range(20):
            Cliente.objects.create(nombre=f"Cliente {i:02d}")
        resp = self.client.get(reverse("cliente_list") + "?q=Cliente&otro=x")
        self.assertContains(resp, "?q=Cliente&amp;otro=x&amp;page=2")
