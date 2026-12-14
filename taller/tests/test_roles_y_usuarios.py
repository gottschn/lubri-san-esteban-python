"""Tests: roles y usuarios."""
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.urls import reverse

from taller.models import Auditoria, Venta
from taller.servicios import cuenta_corriente as cc

from .base import BaseTest


class RolesTests(BaseTest):
    """Tests de roles."""
    def setUp(self):
        """Prepara los datos comunes de cada test."""
        super().setUp()
        call_command("crear_roles", stdout=StringIO())
        self.empleado = User.objects.create_user("empleado", password="x")
        self.empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(self.empleado)

    def test_empleado_vende_y_cobra(self):
        """Prueba: empleado vende y cobra."""
        self.assertEqual(self.vender([(self.bc, "1", "")]).status_code, 302)
        venta = Venta.objects.get()
        self.assertEqual(self.client.get(reverse("venta_cobrar", args=[venta.pk]), follow=True).status_code, 200)
        self.assertEqual(self.pagar("2000", venta=venta).status_code, 302)
        self.assertEqual(self.estado(venta).estado, cc.PAGADA)

    def test_empleado_no_ve_compras_reportes_ni_borra(self):
        """Prueba: empleado no ve compras reportes ni borra."""
        self.vender([(self.bc, "1", "")])
        for url in [reverse("compra_list"), reverse("proveedor_list"), reverse("reportes"),
                    reverse("producto_update", args=[self.bc.pk]), reverse("cliente_baja", args=[self.cliente.pk]),
                    reverse("venta_anular", args=[Venta.objects.get().pk]),
                    reverse("producto_movimientos", args=[self.bidon.pk])]:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_empleado_no_ve_botones_ni_menu_restringidos(self):
        """Prueba: empleado no ve botones ni menu restringidos."""
        resp = self.client.get(reverse("cliente_list"))
        self.assertContains(resp, "Editar")
        for texto in ["Borrar", "Reportes", "Compras", "Proveedores"]:
            self.assertNotContains(resp, texto)

    def test_dueno_ve_todo(self):
        """Prueba: dueno ve todo."""
        dueno = User.objects.create_user("dueno", password="x")
        dueno.groups.add(Group.objects.get(name="Dueño"))
        self.client.force_login(dueno)
        for nombre in ["reportes", "compra_list", "proveedor_list"]:
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)


class UsuariosTests(BaseTest):
    """Tests de usuarios."""
    def setUp(self):
        """Prepara los datos comunes de cada test."""
        super().setUp()
        call_command("crear_roles", stdout=StringIO())
        self.empleado_rol = Group.objects.get(name="Empleado")

    def test_admin_crea_usuario_con_rol_pero_nunca_otro_admin(self):
        """Prueba: admin crea usuario con rol pero nunca otro admin."""
        resp = self.client.post(reverse("usuario_create"), {
            "username": "juan", "password1": "Bidones.2026!", "password2": "Bidones.2026!",
            "rol": self.empleado_rol.pk, "is_superuser": "on", "is_staff": "on"})
        self.assertRedirects(resp, reverse("usuario_list"))
        juan = User.objects.get(username="juan")
        self.assertEqual((juan.is_superuser, juan.is_staff), (False, False))
        self.assertEqual(list(juan.groups.values_list("name", flat=True)), ["Empleado"])
        self.assertTrue(Auditoria.objects.filter(accion="USUARIO_ALTA").exists())

    def test_solo_el_administrador_gestiona_usuarios(self):
        """Prueba: solo el administrador gestiona usuarios."""
        dueno = User.objects.create_user("dueno", password="x")
        dueno.groups.add(Group.objects.get(name="Dueño"))
        self.client.force_login(dueno)
        self.assertEqual(self.client.get(reverse("usuario_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("usuario_create")).status_code, 403)

    def test_administradores_no_se_editan_ni_desactivan_desde_la_app(self):
        """Prueba: administradores no se editan ni desactivan desde la app."""
        otro_admin = User.objects.create_superuser("root", "", "x")
        for nombre in ["usuario_update", "usuario_clave", "usuario_baja"]:
            self.assertEqual(self.client.get(reverse(nombre, args=[otro_admin.pk])).status_code, 404)

    def test_desactivar_no_borra_y_no_deja_entrar(self):
        """Prueba: desactivar no borra y no deja entrar."""
        juan = User.objects.create_user("juan", password="Bidones.2026!")
        self.client.post(reverse("usuario_baja", args=[juan.pk]), {"motivo": "Ya no trabaja"})
        juan.refresh_from_db()
        self.assertFalse(juan.is_active)
        self.client.logout()
        self.assertFalse(self.client.login(username="juan", password="Bidones.2026!"))

    def test_cambiar_clave(self):
        """Prueba: cambiar clave."""
        juan = User.objects.create_user("juan", password="vieja.clave.1")
        self.client.post(reverse("usuario_clave", args=[juan.pk]),
                         {"new_password1": "Nueva.clave.2026", "new_password2": "Nueva.clave.2026"})
        juan.refresh_from_db()
        self.assertTrue(juan.check_password("Nueva.clave.2026"))
