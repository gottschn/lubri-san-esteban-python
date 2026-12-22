"""
Aviso de versión nueva (programa de escritorio).

Una vez por cada vez que se abre el programa, en segundo plano, consulta en GitHub cuál es la última
versión publicada en Releases. Si es más nueva que la instalada, el menú muestra un aviso con el link
para descargarla. Sin internet, con el repositorio privado o si GitHub no responde, no pasa nada:
el programa sigue igual y no avisa.
"""
import json
import logging
import re
import threading
import urllib.request

from django.conf import settings

log = logging.getLogger(__name__)
_resultado = {"buscado": False, "nueva": None}
_candado = threading.Lock()


def version_instalada():
    """La versión de este programa ("dev" si no es una versión publicada)."""
    try:
        from escritorio.version import VERSION
    except ImportError:
        return "dev"
    return VERSION


def como_tupla(texto):
    """"v1.10.2" -> (1, 10, 2), para comparar versiones. None si no es una versión."""
    numeros = re.findall(r"\d+", texto or "")
    return tuple(int(n) for n in numeros[:3]) if numeros else None


def buscar():
    """Consulta la última versión publicada en GitHub y guarda el resultado (no lanza errores)."""
    url = f"https://api.github.com/repos/{settings.REPO_GITHUB}/releases/latest"
    try:
        pedido = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                      "User-Agent": "SanEsteban"})
        with urllib.request.urlopen(pedido, timeout=8) as respuesta:
            datos = json.load(respuesta)
    except (OSError, ValueError) as error:
        log.info("No se pudo buscar si hay versión nueva: %s", error)
        return
    ultima, instalada = como_tupla(datos.get("tag_name")), como_tupla(version_instalada())
    if ultima and instalada and ultima > instalada:
        _resultado["nueva"] = {"version": datos["tag_name"], "url": datos.get("html_url", "")}


def version_nueva():
    """Datos de la versión nueva si la hay ({"version", "url"}), o None. La primera vez que se
    llama arranca la búsqueda en segundo plano, así ninguna pantalla espera a GitHub."""
    if not settings.ESCRITORIO or version_instalada() == "dev":
        return None
    with _candado:
        if not _resultado["buscado"]:
            _resultado["buscado"] = True
            threading.Thread(target=buscar, name="buscar-actualizacion", daemon=True).start()
    return _resultado["nueva"]
