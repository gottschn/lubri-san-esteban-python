"""Tests: configuracion."""
from pathlib import Path

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from taller.models import (
    Compra,
    MovimientoStock,
    Producto,
    Venta,
)

RAIZ = Path(__file__).resolve().parents[2]  # la carpeta que tiene manage.py


class ConfiguracionTests(TestCase):
    """Tests de configuracion."""
    def test_produccion_exige_clave_secreta(self):
        """Con DEBUG apagado y sin DJANGO_SECRET_KEY, la app no arranca (en vez de usar la de desarrollo)."""
        import os
        import subprocess
        import sys
        # Vacía (y no ausente): así tampoco la toma del .env, que solo completa lo que falta.
        entorno = {**os.environ, "DJANGO_SECRET_KEY": "", "DJANGO_DEBUG": "0"}
        r = subprocess.run([sys.executable, "manage.py", "check"], env=entorno, capture_output=True, text=True,
                           cwd=RAIZ)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", r.stderr)


class MotorDeBaseTests(TestCase):
    """Dos motores (PostgreSQL y SQLite del programa de escritorio), las mismas reglas."""

    def test_postgres_sin_datos_de_la_base_no_arranca_y_dice_que_falta(self):
        """Con PostgreSQL y sin conexión configurada no cae en otra base: avisa qué falta."""
        import os
        import subprocess
        import sys
        # DB_USER se fija para que el mensaje sea el mismo con o sin .env (en GitHub Actions no hay).
        entorno = {**os.environ, "DB_MOTOR": "postgres", "DB_NAME": "", "DB_PASSWORD": "", "DB_USER": "app"}
        r = subprocess.run([sys.executable, "manage.py", "check"], env=entorno, capture_output=True, text=True,
                           cwd=RAIZ)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Faltan DB_NAME, DB_PASSWORD", r.stderr)

    def test_motor_desconocido_no_arranca(self):
        """Prueba: motor desconocido no arranca."""
        import os
        import subprocess
        import sys
        entorno = {**os.environ, "DB_MOTOR": "mysql"}
        r = subprocess.run([sys.executable, "manage.py", "check"], env=entorno, capture_output=True, text=True,
                           cwd=RAIZ)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("DB_MOTOR", r.stderr)

    def test_la_base_es_la_configurada(self):
        """Prueba: la base es la configurada."""
        from django.conf import settings
        from django.db import connection
        esperado = {"postgres": "postgresql", "sqlite": "sqlite"}[settings.DB_MOTOR]
        self.assertEqual(connection.vendor, esperado)

    def test_la_base_rechaza_borrar_y_retocar_la_auditoria(self):
        """En SQLite la regla "nada se borra" la cumplen triggers (en PostgreSQL, los permisos de
        lubri_app, que se prueban en GitHub Actions porque los tests corren como lubri_admin)."""
        from django.db import IntegrityError, connection, transaction

        from taller.models import Auditoria, Cliente
        if connection.vendor != "sqlite":
            self.skipTest("En PostgreSQL lo comprueba GitHub Actions con el usuario lubri_app")
        cliente = Cliente.objects.create(nombre="Para borrar")
        registro = Auditoria.objects.create(accion="LOGIN", detalle="x")
        for intento in (cliente.delete,
                        lambda: Auditoria.objects.filter(pk=registro.pk).update(detalle="retocado"),
                        lambda: Auditoria.objects.filter(pk=registro.pk).delete(),
                        lambda: User.objects.create_user("borrable").delete()):
            with self.subTest(intento=intento), self.assertRaises(IntegrityError), transaction.atomic():
                intento()
        self.assertTrue(Cliente.objects.filter(pk=cliente.pk).exists())
        registro.refresh_from_db()
        self.assertEqual(registro.detalle, "x")


class BasesDelSistemaTests(TestCase):
    """Hace cumplir las reglas de BASES_DEL_SISTEMA.md: si alguien agrega un modelo
    o un admin que las rompe, este test falla."""

    def test_ningun_admin_permite_borrar(self):
        """Prueba: ningun admin permite borrar."""
        from django.contrib import admin
        from django.test import RequestFactory
        pedido = RequestFactory().get("/admin/")
        pedido.user = User.objects.create_superuser("root", "", "x")
        self.assertNotIn("delete_selected", admin.site._actions)
        for modelo, model_admin in admin.site._registry.items():
            with self.subTest(modelo=modelo.__name__):
                self.assertFalse(model_admin.has_delete_permission(pedido))

    def test_admin_no_modifica_stock(self):
        """Prueba: admin no modifica stock."""
        from django.contrib import admin
        from django.test import RequestFactory
        pedido = RequestFactory().get("/admin/")
        pedido.user = User.objects.create_superuser("root", "", "x")
        for modelo in (Venta, Compra, MovimientoStock):
            with self.subTest(modelo=modelo.__name__):
                self.assertFalse(admin.site._registry[modelo].has_change_permission(pedido))
        self.assertIn("stock", admin.site._registry[Producto].readonly_fields)

    def test_todo_modelo_tiene_baja_logica_o_anulacion(self):
        """Prueba: todo modelo tiene baja logica o anulacion."""
        from django.apps import apps

        from taller.models import BajaLogica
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


class PWATests(TestCase):
    """Tests de p w a."""
    def test_manifest_service_worker_y_pagina_sin_conexion(self):
        """Prueba: manifest service worker y pagina sin conexion."""
        import json
        manifest = json.loads(self.client.get("/manifest.webmanifest").content)
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual({i["sizes"] for i in manifest["icons"]}, {"192x192", "512x512"})
        sw = self.client.get("/sw.js")
        self.assertEqual(sw["Content-Type"], "application/javascript")
        self.assertContains(sw, reverse("offline"))
        self.assertContains(self.client.get(reverse("offline")), "Sin conexión")
        self.assertContains(self.client.get(reverse("login")), 'rel="manifest"')

    def test_las_pantallas_no_dependen_de_internet(self):
        """Bootstrap y las fuentes se sirven desde el propio sistema: el programa de escritorio
        tiene que verse bien aunque la PC no tenga internet."""
        from django.contrib.staticfiles import finders
        html = self.client.get(reverse("login")).content.decode()
        for externo in ("cdn.jsdelivr", "fonts.googleapis", "fonts.gstatic"):
            self.assertNotIn(externo, html)
        for archivo in ("taller/vendor/bootstrap/bootstrap.min.css", "taller/vendor/bootstrap/bootstrap.bundle.min.js",
                        "taller/vendor/fuentes/fuentes.css", "taller/vendor/fuentes/inter.woff"):
            with self.subTest(archivo=archivo):
                self.assertIsNotNone(finders.find(archivo))
