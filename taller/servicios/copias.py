"""
Copias de seguridad de la base SQLite (programa de escritorio).

La base del programa es UN archivo. Una copia es otro archivo igual, hecho con la API de backup
de SQLite: se puede copiar con el programa abierto y queda consistente (no a medio escribir).

Cuándo se hace una copia:
  - al abrir el programa, una vez por día ("diaria")
  - antes de actualizar la estructura de la base ("antes-de-actualizar")
  - cuando el Dueño toca "Hacer copia ahora" ("manual")
Se guardan las últimas COPIAS_A_CONSERVAR; las más viejas se descartan.

Para volver a una copia: cerrar el programa y reemplazar el archivo de la base por la copia
(los pasos están en ESCRITORIO.md).
"""
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from django.conf import settings

COPIAS_A_CONSERVAR = 30
PREFIJO = "sanesteban-"
# Solo nombres hechos por este módulo: evita que alguien pida "../../otro-archivo".
NOMBRE_VALIDO = re.compile(r"^sanesteban-\d{4}-\d{2}-\d{2}_\d{6,12}-[a-z-]+\.sqlite3$")


class CopiaError(Exception):
    """Error al hacer una copia de seguridad."""
    pass


def disponible():
    """Hay copias solo en el programa de escritorio (SQLite + carpeta de copias configurada)."""
    return settings.DB_MOTOR == "sqlite" and bool(settings.BACKUPS_DIR)


def carpeta():
    """Devuelve la carpeta de copias, y la crea si no existe."""
    ruta = Path(settings.BACKUPS_DIR)
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def archivo_base():
    """Devuelve la ruta del archivo de la base."""
    return Path(settings.DATABASES["default"]["NAME"])


def hacer_copia(motivo="manual", origen=None, destino=None):
    """Copia la base a `destino` (por defecto, la carpeta de copias) y comprueba que la copia
    esté sana. Devuelve la ruta del archivo nuevo."""
    origen = Path(origen or archivo_base())
    if not origen.exists():
        raise CopiaError(f"No existe la base {origen}")
    destino = Path(destino or carpeta())
    destino.mkdir(parents=True, exist_ok=True)
    ahora = datetime.now()
    archivo = destino / f"{PREFIJO}{ahora:%Y-%m-%d_%H%M%S}-{motivo}.sqlite3"
    if archivo.exists():  # dos copias en el mismo segundo
        archivo = destino / f"{PREFIJO}{ahora:%Y-%m-%d_%H%M%S%f}-{motivo}.sqlite3"
    fuente = sqlite3.connect(origen)
    copia = sqlite3.connect(archivo)
    try:
        with copia:
            fuente.backup(copia)
        # La copia sale del modo WAL: así es un único archivo, fácil de llevar en un pendrive.
        copia.execute("PRAGMA journal_mode=DELETE")
        resultado = copia.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        copia.close()
        fuente.close()
    if resultado != "ok":
        archivo.unlink(missing_ok=True)
        raise CopiaError(f"La copia salió dañada ({resultado}); no se guardó.")
    descartar_viejas(destino)
    return archivo


def listar(destino=None):
    """Copias de la más nueva a la más vieja: [(ruta, fecha, tamaño en bytes), ...]."""
    destino = Path(destino or carpeta())
    copias = [a for a in destino.glob(f"{PREFIJO}*.sqlite3") if NOMBRE_VALIDO.match(a.name)]
    copias.sort(key=lambda a: a.name, reverse=True)
    return [(a, datetime.fromtimestamp(a.stat().st_mtime), a.stat().st_size) for a in copias]


def descartar_viejas(destino=None, conservar=COPIAS_A_CONSERVAR):
    """Las copias son archivos del programa (no datos del negocio): se descartan las más viejas
    para no llenar el disco."""
    for archivo, _, _ in listar(destino)[conservar:]:
        archivo.unlink(missing_ok=True)


def copia_diaria_si_falta(destino=None):
    """Hace la copia del día si todavía no hay ninguna de hoy. Devuelve la ruta o None."""
    hoy = f"{PREFIJO}{datetime.now():%Y-%m-%d}_"
    if any(a.name.startswith(hoy) for a, _, _ in listar(destino)):
        return None
    if not archivo_base().exists():
        return None
    return hacer_copia("diaria", destino=destino)


def buscar(nombre, destino=None):
    """La ruta de una copia por su nombre, o None si el nombre no es válido o no existe."""
    if not NOMBRE_VALIDO.match(nombre or ""):
        return None
    archivo = Path(destino or carpeta()) / nombre
    return archivo if archivo.is_file() else None
