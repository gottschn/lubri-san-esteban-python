"""Tests: auditoria."""
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.urls import reverse

from taller.models import Auditoria

from .base import BaseTest


class AuditoriaTests(BaseTest):
    """Tests de auditoria."""
    def test_registra_login_venta_pago_y_baja_con_ip(self):
        """Prueba: registra login venta pago y baja con ip."""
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
        """Prueba: solo el dueno ve la auditoria y nadie la edita."""
        call_command("crear_roles", stdout=StringIO())
        empleado = User.objects.create_user("empleado", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.client.get(reverse("auditoria_list")).status_code, 403)
        dueno = Group.objects.get(name="Dueño")
        self.assertEqual(sorted(p.codename for p in dueno.permissions.filter(content_type__model="auditoria")),
                         ["view_auditoria"])  # no existen add/change/delete
