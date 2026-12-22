"""
Comando: `python manage.py exportar_escritorio [archivo.sqlite3] [--reemplazar]`

Pasa TODOS los datos de la base actual (PostgreSQL) a un archivo SQLite listo para el programa
de escritorio: clientes, ventas, pagos, compras, stock con su historial, usuarios (con sus
contraseñas, que viajan cifradas), roles y la auditoría completa. Se conservan los números
(el remito #12 sigue siendo el #12).

Después:
  1. cerrar el programa de escritorio en la PC,
  2. copiar el archivo a %LOCALAPPDATA%\\SanEsteban\\sanesteban.sqlite3,
  3. abrir el programa.
Al terminar compara cantidades y totales entre las dos bases: si algo no coincide, avisa y falla.
"""
import os
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.models import Sum

from taller.servicios import copias

ALIAS = "escritorio"
# Lo que no se copia: Django lo vuelve a armar solo (tipos y permisos) o no sirve en otra PC (sesiones).
EXCLUIR = ["contenttypes", "auth.permission", "sessions", "admin.logentry"]


class Command(BaseCommand):
    """Copia todos los datos a un archivo SQLite para el programa de escritorio."""
    help = "Copia todos los datos a un archivo SQLite para el programa de escritorio."

    def add_arguments(self, parser):
        """Archivo de destino y opción --reemplazar."""
        parser.add_argument("archivo", nargs="?", default="sanesteban.sqlite3")
        parser.add_argument("--reemplazar", action="store_true",
                            help="Si el archivo ya existe, lo guarda en copias/ y lo reemplaza.")

    def handle(self, *args, archivo, reemplazar, **options):
        """Crea el archivo, copia los datos y verifica que coincidan."""
        destino = Path(archivo).resolve()
        if destino.exists():
            if not reemplazar:
                raise CommandError(f"{destino} ya existe. Usá --reemplazar (antes se guarda una copia).")
            copia = copias.hacer_copia("antes-de-importar", origen=destino, destino=destino.parent / "copias")
            self.stdout.write(f"Copia del archivo anterior: {copia}")
            for extra in ("", "-wal", "-shm"):
                Path(f"{destino}{extra}").unlink(missing_ok=True)

        self.abrir_destino(destino)
        try:
            self.crear_tablas(destino)
            with tempfile.TemporaryDirectory() as tmp:
                volcado = Path(tmp) / "datos.json"
                self.stdout.write("Copiando los datos...")
                # Claves naturales: usuarios y roles se enlazan por su nombre (no por número), así
                # coinciden con los roles que ya armó el migrate del archivo nuevo.
                # El archivo se escribe en UTF-8 a mano: en Windows, dumpdata usaría la codificación
                # del sistema (cp1252) y loaddata no podría leer las ñ y los acentos.
                with open(volcado, "w", encoding="utf-8") as archivo_json:
                    call_command("dumpdata", exclude=EXCLUIR, natural_foreign=True, natural_primary=True,
                                 stdout=archivo_json, indent=None, verbosity=0)
                call_command("loaddata", str(volcado), database=ALIAS, verbosity=0)
            diferencias = self.comparar()
        finally:
            connections[ALIAS].close()
            del connections[ALIAS]
        if diferencias:
            for d in diferencias:
                self.stdout.write(self.style.ERROR(f"DIFERENCIA {d}"))
            raise CommandError("La copia no coincide con la base original: no usar este archivo.")
        self.stdout.write(self.style.SUCCESS(
            f"Listo: {destino}\nCerrá el programa en la PC y copiá este archivo como "
            f"%LOCALAPPDATA%\\SanEsteban\\sanesteban.sqlite3"))

    def crear_tablas(self, destino):
        """`migrate` en otro proceso, con la configuración del programa de escritorio (SQLite):
        así el archivo queda igual que uno creado por el programa (roles, triggers, WAL)."""
        self.stdout.write("Creando las tablas en el archivo nuevo...")
        entorno = {**os.environ, "DB_MOTOR": "sqlite", "DB_ARCHIVO": str(destino)}
        r = subprocess.run([sys.executable, str(Path(settings.BASE_DIR) / "manage.py"), "migrate", "-v0"],
                           env=entorno, capture_output=True, text=True)
        if r.returncode:
            raise CommandError(f"No se pudieron crear las tablas:\n{r.stderr}")

    def abrir_destino(self, destino):
        """Abre el archivo SQLite como segunda conexión (alias 'escritorio') solo mientras dura el
        comando: no se agrega a settings.DATABASES."""
        from django.db.utils import load_backend
        configuracion = connections.configure_settings({
            "default": connections.settings["default"],
            ALIAS: {"ENGINE": "django.db.backends.sqlite3", "NAME": str(destino)},
        })[ALIAS]
        connections[ALIAS] = load_backend(configuracion["ENGINE"]).DatabaseWrapper(configuracion, ALIAS)

    def comparar(self):
        """Mismas cantidades en cada tabla y mismos totales de plata y stock."""
        diferencias = []
        for modelo in apps.get_models():
            if modelo._meta.app_label in ("contenttypes", "sessions", "admin") or modelo._meta.model_name == "permission":
                continue
            origen, copia = modelo.objects.count(), modelo.objects.using(ALIAS).count()
            if origen != copia:
                diferencias.append(f"{modelo._meta.label}: {origen} registros, en la copia {copia}")
            elif origen:
                self.stdout.write(f"OK  {modelo._meta.label}: {origen}")
        for modelo, campo in [("taller.Pago", "monto"), ("taller.Compra", "total"),
                              ("taller.VentaItem", "cantidad"), ("taller.Producto", "stock")]:
            m = apps.get_model(modelo)
            origen = m.objects.aggregate(t=Sum(campo))["t"] or Decimal(0)
            copia = m.objects.using(ALIAS).aggregate(t=Sum(campo))["t"] or Decimal(0)
            if Decimal(origen) != Decimal(copia):
                diferencias.append(f"suma de {modelo}.{campo}: {origen}, en la copia {copia}")
        return diferencias
