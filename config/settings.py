"""
Configuración del proyecto.
Este archivo NO tiene lógica de negocio: solo le dice a Django qué apps usar,
dónde está la base de datos, el idioma, etc.

Los datos secretos o que cambian según la máquina (clave secreta, modo debug,
base de datos) se leen de VARIABLES DE ENTORNO, no se escriben en el código.
Para no tener que cargarlas a mano, se pueden poner en un archivo `.env`
(ver `.env.example`). El `.env` NO se sube a GitHub.
"""
import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def cargar_env(ruta):
    """Lee un archivo .env con líneas CLAVE=valor y las pone como variables de entorno.
    Las que ya estén definidas en el sistema tienen prioridad (setdefault)."""
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if linea and not linea.startswith("#") and "=" in linea:
            clave, valor = linea.split("=", 1)
            os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


cargar_env(BASE_DIR / ".env")

# Si no hay variable, se usan valores de desarrollo (sirven para la PC propia y los tests).
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or "django-insecure-solo-para-desarrollo"
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")

if not DEBUG and SECRET_KEY.startswith("django-insecure"):
    raise RuntimeError("Con DJANGO_DEBUG=0 hay que definir DJANGO_SECRET_KEY (ver .env.example).")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",          # usuarios y login
    "django.contrib.contenttypes",
    "django.contrib.sessions",      # mantiene la sesión iniciada
    "django.contrib.messages",      # mensajes tipo "Cliente guardado"
    "django.contrib.staticfiles",
    "taller",                       # nuestra app
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,  # busca templates dentro de cada app (taller/templates)
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "taller.servicios.contexto.sistema",  # menú "Copias" en el programa de escritorio
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Modo escritorio: el programa instalado en una PC (.exe). Lo activa el lanzador
# (escritorio/lanzador.py); no hace falta tocar nada a mano.
ESCRITORIO = os.environ.get("SANESTEBAN_ESCRITORIO") == "1"

# Base de datos: dos motores, el MISMO código.
#   DB_MOTOR=postgres (por defecto) -> desarrollo, tests, GitHub Actions y la versión online.
#   DB_MOTOR=sqlite                 -> el programa de escritorio: la base es un solo archivo.
# En los dos, la base misma rechaza los borrados (ver taller/apps.py).
DB_MOTOR = os.environ.get("DB_MOTOR", "postgres").lower()
COMANDOS_DE_ADMINISTRADOR = {"migrate", "makemigrations", "test", "showmigrations", "sqlmigrate"}
COMANDO = sys.argv[1] if len(sys.argv) > 1 else ""
DB_USUARIO_APP = os.environ.get("DB_USER", "")

if DB_MOTOR == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.environ.get("DB_ARCHIVO") or BASE_DIR / "sanesteban.sqlite3",
            "OPTIONS": {
                # WAL: lecturas y escrituras a la vez, y aguanta mejor un corte de luz.
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
                # Cada escritura toma la base desde el principio: evita "database is locked".
                "transaction_mode": "IMMEDIATE",
                "timeout": 20,
            },
        }
    }
elif DB_MOTOR == "postgres":
    # PostgreSQL tiene DOS usuarios:
    #   DB_USER        -> el que usa la app día a día. NO tiene permiso DELETE: la base misma
    #                     rechaza cualquier borrado (todas las bajas son lógicas).
    #   DB_ADMIN_USER  -> dueño de la base. Solo se usa para los comandos que cambian la
    #                     estructura (migrate) o crean una base temporal (test).
    faltan = [v for v in ("DB_NAME", "DB_USER", "DB_PASSWORD") if not os.environ.get(v)]
    if faltan:
        raise ImproperlyConfigured(
            f"Faltan {', '.join(faltan)} en el .env. Con PostgreSQL hay que completar los datos de la base "
            f"(copiá .env.example como .env; la base se crea con postgres/crear_base.sql).")
    usar_admin = COMANDO in COMANDOS_DE_ADMINISTRADOR and os.environ.get("DB_ADMIN_USER")
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",   # requiere psycopg (está en requirements.txt)
            "NAME": os.environ["DB_NAME"],
            "USER": os.environ["DB_ADMIN_USER"] if usar_admin else DB_USUARIO_APP,
            "PASSWORD": os.environ.get("DB_ADMIN_PASSWORD" if usar_admin else "DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }
else:
    raise ImproperlyConfigured(f"DB_MOTOR={DB_MOTOR!r} no existe: usá postgres o sqlite.")

# Contraseñas: mínimo 8 caracteres, que no se parezcan al usuario, que no sean de las
# más usadas ("12345678", "password") y que no sean solo números.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sesión: se cierra sola después de un rato SIN USO (por si queda abierta en un celular).
# Cada pedido renueva el plazo. Se cambia con SESION_MINUTOS en el .env.
SESSION_COOKIE_AGE = int(os.environ.get("SESION_MINUTOS", "120")) * 60
SESSION_SAVE_EVERY_REQUEST = True

# Con HTTPS (en el servidor, DJANGO_HTTPS=1): las cookies de sesión y CSRF solo viajan cifradas.
if os.environ.get("DJANGO_HTTPS") == "1":
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Buenos_Aires"
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = True  # $ 1.322.500,00

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"  # `collectstatic` junta acá los archivos para el servidor

# Carpeta de backups (la arma el lanzador de escritorio).
BACKUPS_DIR = os.environ.get("SANESTEBAN_BACKUPS", "")
# Repositorio donde se publican las versiones (para avisar si hay una nueva).
REPO_GITHUB = os.environ.get("SANESTEBAN_REPO", "gottschn/lubri-san-esteban-python")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Login
LOGIN_URL = "login"                 # a dónde manda si no estás logueado
LOGIN_REDIRECT_URL = "inicio"       # a dónde va después de loguearse
LOGOUT_REDIRECT_URL = "login"

# Mail (para el resumen semanal). Si no se configura, no se manda nada.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER or "sistema@sanesteban.local")

# Días que dura el link de estado de cuenta que se manda al cliente por WhatsApp.
ESTADO_CUENTA_DIAS = int(os.environ.get("ESTADO_CUENTA_DIAS", "30"))
