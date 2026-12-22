"""
Copias de seguridad de la base SQLite (programa de escritorio).

La base del programa es UN archivo. Una copia es otro archivo igual, hecho con la API de backup
de SQLite: se puede copiar con el programa abierto y queda consistente (no a medio escribir).

Cuándo se hace una copia:
  - al abrir el programa, una vez por día ("diaria")
  - antes de actualizar la estructura de la base ("antes-de-actualizar")
  - cuando el Dueño toca "Hacer copia ahora" ("manual")
Se guardan las últimas COPIAS_A_CONSERVAR; las más viejas se descartan.

Copia fuera de la PC: si el Dueño elige una carpeta extra (una carpeta de Google Drive o un
pendrive), cada copia se guarda también ahí. Si la PC se rompe, los datos siguen a salvo.

Volver a una copia: `restaurar()` primero guarda la base actual ("antes-de-restaurar") y después
la reemplaza por la copia elegida, con el programa abierto.
"""
import logging
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from django.conf import settings

log = logging.getLogger(__name__)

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


def archivo_config_extra():
    """Archivo donde se anota la carpeta extra (al lado de la base, en la carpeta de datos)."""
    return archivo_base().parent / "copias_extra.txt"


def carpeta_extra():
    """La carpeta extra elegida (Drive o pendrive), o None si no hay ninguna."""
    try:
        texto = archivo_config_extra().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Path(texto) if texto else None


def elegir_carpeta_extra(ruta):
    """Guarda la carpeta extra. Vacía = dejar de copiar afuera. Lanza CopiaError si no sirve."""
    ruta = (ruta or "").strip().strip('"')
    if ruta:
        carpeta_nueva = Path(ruta)
        if not carpeta_nueva.is_dir():
            raise CopiaError(f"No existe la carpeta {ruta}. Revisá que el pendrive esté puesto o que "
                             f"Google Drive esté abierto.")
        prueba = carpeta_nueva / ".prueba-sanesteban"
        try:
            prueba.write_text("ok", encoding="utf-8")
            prueba.unlink()
        except OSError as error:
            raise CopiaError(f"No se puede escribir en {ruta}: {error}") from error
    archivo_config_extra().write_text(ruta, encoding="utf-8")
    return Path(ruta) if ruta else None


def copiar_afuera(archivo):
    """Copia `archivo` a la carpeta extra, si hay una. Devuelve un texto con el problema, o "" si
    salió bien (o si no hay carpeta extra). Nunca impide la copia principal."""
    extra = carpeta_extra()
    if extra is None:
        return ""
    if not extra.is_dir():
        return f"La carpeta extra {extra} no está disponible (¿pendrive desconectado o Drive cerrado?)."
    try:
        shutil.copy2(archivo, extra / Path(archivo).name)
        descartar_viejas(extra)
    except OSError as error:
        log.warning("No se pudo copiar a la carpeta extra: %s", error)
        return f"No se pudo copiar a {extra}: {error}"
    return ""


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


def copia_completa(motivo):
    """Copia de la base del programa en la carpeta de copias y, si hay, también en la carpeta
    extra. Devuelve (archivo, problema): problema es "" si la copia de afuera salió bien."""
    archivo = hacer_copia(motivo)
    return archivo, copiar_afuera(archivo)


def restaurar(copia):
    """Vuelve la base del programa al estado de `copia`.

    Primero guarda la base actual como "antes-de-restaurar" (así el cambio se puede deshacer) y
    después copia los datos con la API de backup de SQLite, que funciona con el programa abierto.
    Devuelve la ruta de la copia de seguridad hecha antes de restaurar.
    """
    copia = Path(copia)
    fuente = sqlite3.connect(copia)
    try:
        if fuente.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise CopiaError(f"La copia {copia.name} está dañada: no se usa.")
    finally:
        fuente.close()
    resguardo, _ = copia_completa("antes-de-restaurar")
    from django.db import connection
    if not connection.in_atomic_block:
        connection.close()  # que Django no tenga la base tomada mientras se reemplaza
    fuente = sqlite3.connect(copia)
    base = sqlite3.connect(archivo_base(), timeout=20)
    try:
        fuente.backup(base)
    finally:
        base.close()
        fuente.close()
    return resguardo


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
    if destino is not None:
        return hacer_copia("diaria", destino=destino)
    archivo, problema = copia_completa("diaria")
    if problema:
        log.warning(problema)
    return archivo


def fecha_de(archivo):
    """Fecha y hora de una copia, leída de su nombre."""
    texto = Path(archivo).name[len(PREFIJO):len(PREFIJO) + 17]
    return datetime.strptime(texto, "%Y-%m-%d_%H%M%S")


def buscar(nombre, destino=None):
    """La ruta de una copia por su nombre, o None si el nombre no es válido o no existe."""
    if not NOMBRE_VALIDO.match(nombre or ""):
        return None
    archivo = Path(destino or carpeta()) / nombre
    return archivo if archivo.is_file() else None
