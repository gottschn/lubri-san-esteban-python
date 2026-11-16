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


class SoloPostgresTests(TestCase):
    def test_sin_datos_de_la_base_no_arranca_y_dice_que_falta(self):
        """El sistema usa solo PostgreSQL: sin conexión configurada no cae en otra base, avisa."""
        import os
        import subprocess
        import sys
        entorno = {**os.environ, "DB_NAME": "", "DB_PASSWORD": ""}
        r = subprocess.run([sys.executable, "manage.py", "check"], env=entorno, capture_output=True, text=True,
                           cwd=RAIZ)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Faltan DB_NAME, DB_PASSWORD", r.stderr)

    def test_la_base_es_postgresql(self):
        from django.db import connection
        self.assertEqual(connection.vendor, "postgresql")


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
