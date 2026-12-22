"""Tests: aviso de versión nueva del programa de escritorio."""
import io
import json
from unittest import mock

from django.test import SimpleTestCase, override_settings

from taller.servicios import actualizacion


def respuesta_github(tag):
    """Respuesta falsa de la API de GitHub con la última versión publicada."""
    cuerpo = json.dumps({"tag_name": tag, "html_url": f"https://github.com/x/releases/tag/{tag}"}).encode()
    return mock.MagicMock(__enter__=lambda s: io.BytesIO(cuerpo), __exit__=lambda *a: False)


class ActualizacionTests(SimpleTestCase):
    """Compara la versión instalada con la última publicada, sin depender de internet."""

    def setUp(self):
        """Cada test arranca sin búsquedas anteriores."""
        actualizacion._resultado.update(buscado=False, nueva=None)

    def test_comparar_versiones(self):
        """Prueba: 1.10.0 es más nueva que 1.9.3 (se compara como números, no como texto)."""
        self.assertGreater(actualizacion.como_tupla("v1.10.0"), actualizacion.como_tupla("1.9.3"))
        self.assertIsNone(actualizacion.como_tupla("dev"))

    def test_avisa_si_hay_una_mas_nueva(self):
        """Prueba: con la 1.0.0 instalada y la v1.1.0 publicada, avisa."""
        with mock.patch.object(actualizacion, "version_instalada", return_value="1.0.0"), \
                mock.patch("urllib.request.urlopen", return_value=respuesta_github("v1.1.0")):
            actualizacion.buscar()
        self.assertEqual(actualizacion._resultado["nueva"]["version"], "v1.1.0")

    def test_no_avisa_si_esta_al_dia(self):
        """Prueba: con la misma versión instalada no avisa."""
        with mock.patch.object(actualizacion, "version_instalada", return_value="1.1.0"), \
                mock.patch("urllib.request.urlopen", return_value=respuesta_github("v1.1.0")):
            actualizacion.buscar()
        self.assertIsNone(actualizacion._resultado["nueva"])

    def test_sin_internet_no_pasa_nada(self):
        """Prueba: si GitHub no responde, no hay error ni aviso."""
        with mock.patch.object(actualizacion, "version_instalada", return_value="1.0.0"), \
                mock.patch("urllib.request.urlopen", side_effect=OSError("sin internet")):
            actualizacion.buscar()
        self.assertIsNone(actualizacion._resultado["nueva"])

    @override_settings(ESCRITORIO=False)
    def test_fuera_del_programa_de_escritorio_no_busca(self):
        """Prueba: en la versión web no se consulta GitHub."""
        with mock.patch("threading.Thread") as hilo:
            self.assertIsNone(actualizacion.version_nueva())
        hilo.assert_not_called()
