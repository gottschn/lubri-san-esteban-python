"""
Programa de escritorio de San Esteban: lo que corre al hacer doble clic en SanEsteban.exe.

Qué hace, en orden:
 1. Arma la carpeta de datos (%LOCALAPPDATA%\\SanEsteban) con la base SQLite, la clave secreta y el registro.
 2. Si el programa ya está abierto, solo vuelve a mostrar la ventana (nunca dos a la vez sobre la misma base).
 3. Actualiza la estructura de la base (migrate), con una copia de seguridad antes si hay cambios.
 4. Primer inicio: pide crear el ADMINISTRADOR (única vez; después se crean los demás desde Usuarios).
 5. Copia de seguridad del día.
 6. Levanta el servidor (waitress) solo para esta PC (127.0.0.1) y abre la ventana.
 Al cerrar la ventana se apaga el servidor.

Uso desde el código fuente (sin armar el .exe):   python -m escritorio.lanzador
Prueba automática (la usa GitHub Actions con el .exe ya armado):   SanEsteban.exe --prueba
"""
import argparse
import logging
import logging.handlers
import os
import secrets
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

PUERTO = 8765
NOMBRE = "SanEsteban"
log = logging.getLogger("escritorio")


# ---------------------------------------------------------------- carpetas
def carpeta_documentos():
    """La carpeta Documentos real (en Windows puede estar movida a OneDrive)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            buffer = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)  # 5 = CSIDL_PERSONAL
            if buffer.value:
                return Path(buffer.value)
        except Exception:  # noqa: BLE001 - si falla, la de siempre
            pass
    return Path.home() / "Documents"


def carpeta_datos():
    """Devuelve la carpeta donde el programa guarda la base, la clave y el registro."""
    if os.environ.get("SANESTEBAN_DATOS"):
        return Path(os.environ["SANESTEBAN_DATOS"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / NOMBRE
    return Path.home() / ".local" / "share" / NOMBRE


def carpeta_copias(datos):
    """Devuelve la carpeta donde se guardan las copias de seguridad."""
    if os.environ.get("SANESTEBAN_COPIAS"):
        return Path(os.environ["SANESTEBAN_COPIAS"])
    if os.environ.get("SANESTEBAN_DATOS"):  # pruebas: todo junto
        return datos / "copias"
    return carpeta_documentos() / NOMBRE / "copias"


def clave_secreta(datos):
    """Una clave por PC, creada en el primer inicio y guardada en la carpeta de datos."""
    archivo = datos / "clave_secreta.txt"
    if not archivo.exists():
        archivo.write_text(secrets.token_urlsafe(50), encoding="utf-8")
    return archivo.read_text(encoding="utf-8").strip()


def preparar_entorno(datos):
    """Variables que lee config/settings.py: modo escritorio, SQLite y la carpeta de copias."""
    datos.mkdir(parents=True, exist_ok=True)
    os.environ.update({
        "SANESTEBAN_ESCRITORIO": "1",
        "DB_MOTOR": "sqlite",
        "DB_ARCHIVO": str(datos / "sanesteban.sqlite3"),
        "SANESTEBAN_BACKUPS": str(carpeta_copias(datos)),
        "DJANGO_SECRET_KEY": clave_secreta(datos),
        "DJANGO_DEBUG": "0",
        "DJANGO_ALLOWED_HOSTS": "127.0.0.1,localhost",
        "DJANGO_SETTINGS_MODULE": "config.settings",
    })


def preparar_registro(datos):
    """En el .exe no hay consola: todo (y cualquier error) queda en registro.log."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    manejador = logging.handlers.RotatingFileHandler(datos / "registro.log", maxBytes=1_000_000, backupCount=3,
                                                     encoding="utf-8")
    manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    raiz = logging.getLogger()
    raiz.addHandler(manejador)
    raiz.addHandler(logging.StreamHandler(sys.stderr))
    raiz.setLevel(logging.INFO)


# ---------------------------------------------------------------- servidor
def ya_abierto(puerto):
    """¿Hay un San Esteban respondiendo en ese puerto?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/salud/", timeout=2) as r:
            return r.read().startswith(b"san-esteban")
    except OSError:
        return False


def puerto_libre(preferido):
    """Devuelve el puerto preferido si está libre; si no, cualquier otro libre."""
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", preferido))
        except OSError:
            s.bind(("127.0.0.1", 0))  # el preferido lo usa otro programa: cualquiera libre
        return s.getsockname()[1]


def levantar_servidor(puerto):
    """Arranca el servidor web en un hilo aparte y espera a que responda."""
    from waitress import create_server

    from config.wsgi import application
    servidor = create_server(application, host="127.0.0.1", port=puerto, threads=6, ident=NOMBRE)
    hilo = threading.Thread(target=servidor.run, name="servidor", daemon=True)
    hilo.start()
    for _ in range(50):
        if ya_abierto(puerto):
            break
        time.sleep(0.1)
    log.info("Servidor en http://127.0.0.1:%s", puerto)
    return servidor


# ---------------------------------------------------------------- base
def preparar_base(admin_desde_entorno=False):
    """migrate (con copia antes si hay cambios) + administrador del primer inicio + copia diaria."""
    import django
    django.setup()
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    from taller.servicios import copias

    base_nueva = not copias.archivo_base().exists() or copias.archivo_base().stat().st_size == 0
    if not base_nueva:
        ejecutor = MigrationExecutor(connection)
        if ejecutor.migration_plan(ejecutor.loader.graph.leaf_nodes()):
            log.info("Hay actualizaciones de la base: copia antes de aplicarlas")
            copias.copia_completa("antes-de-actualizar")
    call_command("migrate", interactive=False, verbosity=0)

    if not User.objects.filter(is_superuser=True).exists():
        datos = admin_entorno() if admin_desde_entorno else pedir_admin_en_ventana()
        if datos is None:
            return False
        usuario, clave, cargar_excel = datos
        # Igual que `createsuperuser`: el único lugar donde nace un administrador es la instalación.
        User.objects.create_superuser(usuario, password=clave)
        log.info("Administrador %s creado en el primer inicio", usuario)
        if cargar_excel:
            call_command("cargar_demo", "--sin-usuarios", verbosity=0)
    else:
        try:
            copia = copias.copia_diaria_si_falta()
            if copia:
                log.info("Copia diaria: %s", copia.name)
        except (copias.CopiaError, OSError):
            log.exception("No se pudo hacer la copia diaria")
    return True


def admin_entorno():
    """Lee usuario y clave del administrador desde variables de entorno (modo prueba)."""
    usuario = os.environ.get("SANESTEBAN_ADMIN_USUARIO")
    clave = os.environ.get("SANESTEBAN_ADMIN_CLAVE")
    if not usuario or not clave:
        log.error("Falta SANESTEBAN_ADMIN_USUARIO / SANESTEBAN_ADMIN_CLAVE para crear el administrador")
        return None
    return usuario, clave, os.environ.get("SANESTEBAN_CARGAR_EXCEL") == "1"


def pedir_admin_en_ventana():
    """Pide los datos del administrador en una ventana; sin tkinter, por consola."""
    try:
        from escritorio.primer_inicio import pedir_admin
    except ImportError:  # sin tkinter (no pasa en Windows): por consola
        return pedir_admin_por_consola()
    return pedir_admin()


def pedir_admin_por_consola():
    """Pide por consola usuario y contraseña del administrador, validando la contraseña."""
    import getpass

    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError
    print("Primer inicio: crear el ADMINISTRADOR del sistema.")
    usuario = input("Usuario: ").strip()
    while True:
        clave = getpass.getpass("Contraseña: ")
        try:
            validate_password(clave)
        except ValidationError as error:
            print(" ".join(error.messages))
            continue
        if clave == getpass.getpass("Repetir contraseña: "):
            break
        print("Las contraseñas no coinciden.")
    cargar = input("¿Cargar los datos de la planilla Excel? (s/n): ").strip().lower().startswith("s")
    return usuario, clave, cargar


# ---------------------------------------------------------------- ventana
def mostrar(url, servidor):
    """Ventana propia (pywebview). Si no se puede, el navegador más una ventanita para cerrar."""
    try:
        import webview
        webview.create_window("San Esteban", url, width=1280, height=820, min_size=(380, 600))
        webview.start()
        return
    except Exception:  # noqa: BLE001 - sin pywebview o sin WebView2: el navegador
        log.info("Sin ventana propia: se abre el navegador")
    webbrowser.open(url)
    try:
        from escritorio.primer_inicio import ventana_control
    except ImportError:
        threading.Event().wait()  # sin tkinter: queda andando hasta que se cierre el proceso
        return
    ventana_control(url)


def prueba(puerto):
    """Smoke test: el servidor responde, el login se ve y los estilos se sirven sin internet."""
    errores = []
    for ruta, esperado in [("/salud/", b"san-esteban"), ("/login/", b"San Esteban"),
                           ("/static/taller/vendor/bootstrap/bootstrap.min.css", b"Bootstrap"),
                           ("/static/taller/vendor/fuentes/inter.woff", b"wOFF")]:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{puerto}{ruta}", timeout=10) as r:
                if esperado not in r.read():
                    errores.append(f"{ruta}: no tiene {esperado!r}")
        except OSError as error:
            errores.append(f"{ruta}: {error}")
    for e in errores:
        log.error("PRUEBA FALLÓ %s", e)
    if not errores:
        log.info("PRUEBA OK")
    return not errores


def main(argv=None):
    """Arranca el programa de escritorio: prepara la base, levanta el servidor y abre la ventana."""
    parser = argparse.ArgumentParser(prog=NOMBRE)
    parser.add_argument("--prueba", action="store_true", help="Arranca, se prueba a sí mismo y se cierra.")
    args = parser.parse_args(argv)

    datos = carpeta_datos()
    preparar_entorno(datos)
    preparar_registro(datos)
    log.info("Iniciando %s (datos en %s)", NOMBRE, datos)

    if not args.prueba and ya_abierto(PUERTO):
        log.info("Ya estaba abierto: se muestra de nuevo")
        mostrar_existente(f"http://127.0.0.1:{PUERTO}/")
        return 0

    try:
        if not preparar_base(admin_desde_entorno=args.prueba):
            log.info("Primer inicio cancelado")
            return 1
    except Exception:
        log.exception("No se pudo preparar la base")
        avisar_error(datos)
        return 1

    puerto = puerto_libre(0 if args.prueba else PUERTO)
    servidor = levantar_servidor(puerto)
    try:
        if args.prueba:
            return 0 if prueba(puerto) else 1
        mostrar(f"http://127.0.0.1:{puerto}/", servidor)
    finally:
        servidor.close()
        log.info("Programa cerrado")
    return 0


def mostrar_existente(url):
    """Muestra el programa que ya estaba abierto, en ventana propia o en el navegador."""
    try:
        import webview
        webview.create_window("San Esteban", url, width=1280, height=820)
        webview.start()
    except Exception:  # noqa: BLE001
        webbrowser.open(url)


def avisar_error(datos):
    """Avisa que el programa no pudo abrir y dónde quedó el detalle del error."""
    texto = f"No se pudo abrir San Esteban.\nEl detalle quedó en:\n{datos / 'registro.log'}"
    try:
        from escritorio.primer_inicio import mensaje_error
        mensaje_error(texto)
    except ImportError:
        print(texto, file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
