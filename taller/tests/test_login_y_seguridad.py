"""Tests: login y seguridad."""
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from taller.models import Auditoria


class LoginTests(TestCase):
    """Tests de login."""
    def test_sin_login_redirige_al_login(self):
        """Prueba: sin login redirige al login."""
        resp = self.client.get(reverse("cliente_list"))
        self.assertRedirects(resp, "/login/?next=/clientes/")

    def test_login_correcto(self):
        """Prueba: login correcto."""
        User.objects.create_user("empleado", password="clave12345")
        resp = self.client.post(reverse("login"), {"username": "empleado", "password": "clave12345"})
        self.assertRedirects(resp, reverse("inicio"))

    def test_login_incorrecto(self):
        """Prueba: login incorrecto."""
        resp = self.client.post(reverse("login"), {"username": "nadie", "password": "x"})
        self.assertContains(resp, "Usuario o contraseña incorrectos")


class SeguridadLoginTests(TestCase):
    """Tests de seguridad login."""
    def setUp(self):
        """Prepara los datos comunes de cada test."""
        User.objects.create_user("papa", password="Bidones.2026!")

    def intentar(self, clave, ip="127.0.0.1"):
        """Intenta entrar con la clave dada desde una IP."""
        return self.client.post(reverse("login"), {"username": "papa", "password": clave}, REMOTE_ADDR=ip)

    def test_bloquea_despues_de_varios_intentos_fallidos(self):
        """Prueba: bloquea despues de varios intentos fallidos."""
        from taller.servicios.seguridad import INTENTOS_MAX
        for _ in range(INTENTOS_MAX):
            self.assertContains(self.intentar("mal"), "Usuario o contraseña incorrectos")
        resp = self.intentar("Bidones.2026!")  # aunque ahora la ponga bien, está bloqueado
        self.assertContains(resp, "Demasiados intentos fallidos")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(Auditoria.objects.filter(accion="LOGIN_BLOQUEADO").exists())

    def test_el_bloqueo_es_solo_desde_esa_ip(self):
        """Prueba: el bloqueo es solo desde esa ip."""
        from taller.servicios.seguridad import INTENTOS_MAX
        for _ in range(INTENTOS_MAX):
            self.intentar("mal", ip="10.0.0.66")
        self.assertRedirects(self.intentar("Bidones.2026!", ip="10.0.0.1"), reverse("inicio"))

    def test_sesion_vence_por_inactividad(self):
        """Prueba: sesion vence por inactividad."""
        from django.conf import settings
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)
        self.assertLessEqual(settings.SESSION_COOKIE_AGE, 8 * 3600)

    def test_contrasenas_debiles_rechazadas(self):
        """Prueba: contrasenas debiles rechazadas."""
        admin = User.objects.create_superuser("root", "", "x")
        self.client.force_login(admin)
        call_command("crear_roles", stdout=StringIO())
        for clave in ["12345678", "corta1", "password"]:
            resp = self.client.post(reverse("usuario_create"), {"username": "nuevo", "password1": clave, "password2": clave,
                                                                "rol": Group.objects.get(name="Empleado").pk})
            self.assertEqual(resp.status_code, 200, clave)
        self.assertFalse(User.objects.filter(username="nuevo").exists())
