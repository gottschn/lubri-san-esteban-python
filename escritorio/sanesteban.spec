# Receta de PyInstaller para armar el programa de escritorio.
#   pip install -r requirements-escritorio.txt
#   pyinstaller escritorio/sanesteban.spec --noconfirm
# Resultado: dist/SanEsteban/SanEsteban.exe (carpeta completa; el instalador la empaqueta).
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

RAIZ = Path(SPECPATH).parent  # noqa: F821 - SPECPATH lo define PyInstaller


def modulos_del_proyecto(paquete):
    """Todos los .py del paquete, leyendo las carpetas (sin importarlos: los modelos y las
    migraciones necesitan Django configurado, y collect_submodules los saltearía en silencio)."""
    base = RAIZ / paquete
    return [".".join(p.relative_to(RAIZ).with_suffix("").parts).removesuffix(".__init__")
            for p in base.rglob("*.py") if "__pycache__" not in p.parts]


ocultos = (
    modulos_del_proyecto("taller") + modulos_del_proyecto("config") + modulos_del_proyecto("escritorio")
    + collect_submodules("waitress")
    + collect_submodules("django.contrib.admin") + collect_submodules("django.contrib.auth")
    + collect_submodules("django.contrib.contenttypes") + collect_submodules("django.contrib.sessions")
    + collect_submodules("django.contrib.messages") + collect_submodules("django.contrib.staticfiles")
    + collect_submodules("django.db.backends.sqlite3") + collect_submodules("django.core.management.commands")
    + collect_submodules("django.template") + collect_submodules("django.templatetags")
    + ["webview"]
)
datos = (
    # Pantallas y archivos estáticos (Bootstrap, fuentes, íconos), con la misma estructura de carpetas.
    [(str(RAIZ / "taller" / carpeta), f"taller/{carpeta}") for carpeta in ("templates", "static")]
    + collect_data_files("django", excludes=["**/*.py", "**/*.pyc"])  # traducciones al castellano, admin
    + [(str(RAIZ / "escritorio" / "recursos"), "escritorio/recursos")]
)

a = Analysis(  # noqa: F821
    [str(RAIZ / "escritorio" / "iniciar.py")],
    pathex=[str(RAIZ)],
    hiddenimports=ocultos,
    datas=datos,
    # El programa de escritorio usa SQLite: no necesita el driver de PostgreSQL.
    excludes=["psycopg", "psycopg2", "psycopg_binary", "django.contrib.postgres", "IPython", "pytest",
              # Opcionales de openpyxl que no se usan (achican el programa).
              "numpy", "PIL", "lxml", "yaml", "psutil", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="SanEsteban",
    icon=str(RAIZ / "escritorio" / "recursos" / "sanesteban.ico"),
    console=False,          # sin ventana negra de consola
    upx=False,              # UPX hace que algunos antivirus lo marquen como sospechoso
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="SanEsteban", upx=False)  # noqa: F821
