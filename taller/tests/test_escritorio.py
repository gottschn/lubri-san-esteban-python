"""Tests: programa de escritorio (copias de seguridad y lanzador)."""
import sqlite3
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.urls import reverse

from taller.models import Auditoria
from taller.servicios import copias

from .base import BaseTest


def carpeta_temporal():
    """Carpeta temporal que tolera que Windows suelte tarde los archivos."""
    # En Windows SQLite puede soltar el archivo un instante tarde: que no falle el test por eso.
    return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


def base_de_prueba(carpeta):
    """Un archivo SQLite chico que hace de 'base del programa'."""
    archivo = Path(carpeta) / "sanesteban.sqlite3"
    con = sqlite3.connect(archivo)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE IF NOT EXISTS t (x)")
    con.execute("INSERT INTO t VALUES (1)")
    con.commit()
    con.close()
    return archivo


class CopiasServicioTests(TestCase):
    """Tests de copias servicio."""
    def setUp(self):
        """Prepara los datos comunes de cada test."""
        self.tmp = carpeta_temporal()
        self.addCleanup(self.tmp.cleanup)
        self.base = base_de_prueba(self.tmp.name)
        self.destino = Path(self.tmp.name) / "copias"

    def test_la_copia_es_un_archivo_sano_con_los_datos(self):
        """Prueba: la copia es un archivo sano con los datos."""
        archivo = copias.hacer_copia("manual", origen=self.base, destino=self.destino)
        self.assertRegex(archivo.name, copias.NOMBRE_VALIDO)
        con = sqlite3.connect(archivo)
        self.assertEqual(con.execute("SELECT x FROM t").fetchone(), (1,))
        self.assertEqual(con.execute("PRAGMA journal_mode").fetchone(), ("delete",))  # un solo archivo
        con.close()

    def test_se_conservan_solo_las_ultimas(self):
        """Prueba: se conservan solo las ultimas."""
        for _ in range(5):
            copias.hacer_copia("manual", origen=self.base, destino=self.destino)
        copias.descartar_viejas(self.destino, conservar=3)
        self.assertEqual(len(copias.listar(self.destino)), 3)

    def test_copia_diaria_una_sola_vez_por_dia(self):
        """Prueba: copia diaria una sola vez por dia."""
        with mock.patch.object(copias, "archivo_base", return_value=self.base):
            self.assertIsNotNone(copias.copia_diaria_si_falta(self.destino))
            self.assertIsNone(copias.copia_diaria_si_falta(self.destino))
        self.assertEqual(len(copias.listar(self.destino)), 1)

    def test_no_se_puede_pedir_cualquier_archivo(self):
        """Prueba: no se puede pedir cualquier archivo."""
        for nombre in ("../sanesteban.sqlite3", "sanesteban.sqlite3", "..\\..\\clave_secreta.txt", ""):
            with self.subTest(nombre=nombre):
                self.assertIsNone(copias.buscar(nombre, self.destino))


class CopiasPantallaTests(BaseTest):
    """Tests de copias pantalla."""
    def setUp(self):
        """Prepara los datos comunes de cada test."""
        super().setUp()
        self.tmp = carpeta_temporal()
        self.addCleanup(self.tmp.cleanup)
        base = base_de_prueba(self.tmp.name)
        parche = mock.patch.object(copias, "archivo_base", return_value=base)
        parche.start()
        self.addCleanup(parche.stop)
        ajustes = override_settings(DB_MOTOR="sqlite", BACKUPS_DIR=str(Path(self.tmp.name) / "copias"))
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def test_el_dueno_hace_y_baja_una_copia_y_queda_auditado(self):
        """Prueba: el dueno hace y baja una copia y queda auditado."""
        respuesta = self.client.post(reverse("copia_hacer"), follow=True)
        self.assertContains(respuesta, "Copia hecha")
        archivo = copias.listar()[0][0]
        self.assertContains(self.client.get(reverse("copias")), archivo.name)
        bajada = self.client.get(reverse("copia_descargar", args=[archivo.name]))
        self.assertEqual(bajada.status_code, 200)
        self.assertEqual(b"".join(bajada.streaming_content)[:15], b"SQLite format 3")
        self.assertEqual(Auditoria.objects.filter(accion="COPIA_SEGURIDAD").count(), 2)

    def test_el_menu_muestra_copias_solo_en_escritorio(self):
        """Prueba: el menu muestra copias solo en escritorio."""
        self.assertContains(self.client.get(reverse("inicio")), reverse("copias"))
        with override_settings(BACKUPS_DIR=""):
            self.assertNotContains(self.client.get(reverse("inicio")), reverse("copias"))
            self.assertEqual(self.client.get(reverse("copias")).status_code, 404)

    def test_el_empleado_no_puede(self):
        """Prueba: el empleado no puede."""
        empleado = User.objects.create_user("emple", password="x")
        empleado.groups.add(Group.objects.get(name="Empleado"))
        self.client.force_login(empleado)
        self.assertEqual(self.client.get(reverse("copias")).status_code, 403)
        self.assertEqual(self.client.post(reverse("copia_hacer")).status_code, 403)

    def test_copias_solo_por_post(self):
        """Prueba: copias solo por post."""
        self.assertEqual(self.client.get(reverse("copia_hacer")).status_code, 405)


class LanzadorTests(TestCase):
    """Tests de lanzador."""
    def test_salud_responde_sin_login_y_sin_datos(self):
        """Prueba: salud responde sin login y sin datos."""
        respuesta = self.client.get("/salud/")
        self.assertEqual(respuesta.content, b"san-esteban ok")

    def test_carpeta_de_datos_configurable_y_clave_estable(self):
        """Prueba: carpeta de datos configurable y clave estable."""
        from escritorio import lanzador
        with carpeta_temporal() as tmp, mock.patch.dict("os.environ", {"SANESTEBAN_DATOS": tmp}):
            self.assertEqual(lanzador.carpeta_datos(), Path(tmp))
            clave = lanzador.clave_secreta(Path(tmp))
            self.assertEqual(clave, lanzador.clave_secreta(Path(tmp)))  # la misma en cada inicio
            self.assertGreater(len(clave), 40)
            self.assertFalse(clave.startswith("django-insecure"))


class ExportarEscritorioTests(BaseTest):
    """Tests de exportar escritorio."""
    def test_pasa_todo_a_un_archivo_sqlite_y_coincide(self):
        """Prueba: pasa todo a un archivo sqlite y coincide."""
        import io

        from django.core.management import call_command

        from taller.models import Venta
        self.vender([(self.bc, 2, "")])
        venta = Venta.objects.latest("id")
        self.pagar(1000, venta=venta)
        with carpeta_temporal() as tmp:
            archivo = Path(tmp) / "sanesteban.sqlite3"
            salida = io.StringIO()
            call_command("exportar_escritorio", str(archivo), stdout=salida)
            self.assertIn("Listo", salida.getvalue())
            con = sqlite3.connect(archivo)
            self.assertEqual(con.execute("SELECT id FROM taller_venta").fetchall(), [(venta.pk,)])  # mismo número
            self.assertEqual(con.execute("SELECT username, is_superuser FROM auth_user").fetchall(), [("admin", 1)])
            with self.assertRaises(sqlite3.IntegrityError):  # sale protegido igual que una base del programa
                con.execute("DELETE FROM taller_venta")
            con.close()
            # Si ya existe no lo pisa, salvo con --reemplazar (y guarda el anterior en copias/).
            from django.core.management.base import CommandError
            with self.assertRaises(CommandError):
                call_command("exportar_escritorio", str(archivo), stdout=io.StringIO())
            call_command("exportar_escritorio", str(archivo), "--reemplazar", stdout=io.StringIO())
            self.assertEqual(len(copias.listar(Path(tmp) / "copias")), 1)
