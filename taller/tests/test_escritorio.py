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


class CopiaAfueraYRestaurarTests(TestCase):
    """Copia en una carpeta extra (Drive o pendrive) y vuelta a una copia."""

    def setUp(self):
        """Base de prueba, carpeta de copias y carpeta extra temporales."""
        self.tmp = carpeta_temporal()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name)
        self.base = base_de_prueba(raiz)
        self.extra = raiz / "drive"
        self.extra.mkdir()
        parche = mock.patch.object(copias, "archivo_base", return_value=self.base)
        parche.start()
        self.addCleanup(parche.stop)
        ajustes = override_settings(DB_MOTOR="sqlite", BACKUPS_DIR=str(raiz / "copias"))
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def filas(self, archivo):
        """Cantidad de filas de la tabla de prueba."""
        con = sqlite3.connect(archivo)
        try:
            return con.execute("SELECT count(*) FROM t").fetchone()[0]
        finally:
            con.close()

    def test_sin_carpeta_extra_la_copia_queda_solo_en_la_pc(self):
        """Prueba: sin carpeta extra, la copia queda solo en la PC."""
        archivo, problema = copias.copia_completa("manual")
        self.assertEqual(problema, "")
        self.assertEqual(list(self.extra.iterdir()), [])
        self.assertTrue(archivo.exists())

    def test_con_carpeta_extra_cada_copia_se_guarda_tambien_afuera(self):
        """Prueba: con carpeta extra, cada copia se guarda también ahí."""
        copias.elegir_carpeta_extra(str(self.extra))
        archivo, problema = copias.copia_completa("manual")
        self.assertEqual(problema, "")
        self.assertTrue((self.extra / archivo.name).exists())

    def test_carpeta_extra_que_no_existe_no_se_acepta(self):
        """Prueba: no se puede elegir una carpeta que no existe."""
        with self.assertRaises(copias.CopiaError):
            copias.elegir_carpeta_extra(str(self.extra / "no-existe"))

    def test_si_se_desconecta_el_pendrive_la_copia_igual_se_hace_y_avisa(self):
        """Prueba: si la carpeta extra desaparece, la copia en la PC se hace igual y se avisa."""
        copias.elegir_carpeta_extra(str(self.extra))
        self.extra.rmdir()
        archivo, problema = copias.copia_completa("manual")
        self.assertTrue(archivo.exists())
        self.assertIn("no está disponible", problema)

    def test_volver_a_una_copia_recupera_los_datos_y_guarda_lo_de_antes(self):
        """Prueba: volver a una copia deja la base como estaba y guarda antes el estado actual."""
        copia = copias.hacer_copia("manual")
        con = sqlite3.connect(self.base)
        con.execute("INSERT INTO t VALUES (2)")
        con.commit()
        con.close()
        self.assertEqual(self.filas(self.base), 2)
        resguardo = copias.restaurar(copia)
        self.assertEqual(self.filas(self.base), 1)        # volvió a como estaba
        self.assertEqual(self.filas(resguardo), 2)        # lo de antes no se perdió
        self.assertIn("antes-de-restaurar", resguardo.name)

    def test_fecha_de_una_copia(self):
        """Prueba: la fecha de una copia se lee de su nombre."""
        self.assertEqual(copias.fecha_de("sanesteban-2026-12-22_153000-manual.sqlite3").hour, 15)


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

    def test_el_dueno_elige_una_carpeta_extra(self):
        """Prueba: el Dueño elige la carpeta extra y queda auditado."""
        extra = Path(self.tmp.name) / "drive"
        extra.mkdir()
        respuesta = self.client.post(reverse("copia_carpeta_extra"), {"carpeta": str(extra)}, follow=True)
        self.assertContains(respuesta, "se guarda también en")
        self.assertEqual(len(list(extra.glob("sanesteban-*.sqlite3"))), 1)
        self.assertTrue(Auditoria.objects.filter(accion="COPIA_SEGURIDAD", detalle__contains="Carpeta extra").exists())

    def test_volver_a_una_copia_pide_confirmar(self):
        """Prueba: sin tildar la confirmación no se restaura nada."""
        self.client.post(reverse("copia_hacer"))
        nombre = copias.listar()[0][0].name
        self.assertContains(self.client.get(reverse("copia_restaurar", args=[nombre])), "Volver a esta copia")
        with mock.patch.object(copias, "restaurar") as restaurar:
            self.client.post(reverse("copia_restaurar", args=[nombre]), {})
            restaurar.assert_not_called()

    def test_volver_a_una_copia_confirmada(self):
        """Prueba: con la confirmación se restaura, se audita y se cierra la sesión."""
        self.client.post(reverse("copia_hacer"))
        nombre = copias.listar()[0][0].name
        with mock.patch.object(copias, "restaurar", return_value=Path("sanesteban-x-antes-de-restaurar.sqlite3")) as r:
            respuesta = self.client.post(reverse("copia_restaurar", args=[nombre]), {"confirmo": "si"})
        r.assert_called_once()
        self.assertContains(respuesta, "el sistema volvió a la copia")
        self.assertTrue(Auditoria.objects.filter(detalle__startswith="Vuelta a la copia").exists())
        self.assertEqual(self.client.get(reverse("copias")).status_code, 302)  # hay que entrar de nuevo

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
