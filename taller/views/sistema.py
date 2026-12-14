"""Sistema: copias de seguridad de la base (solo en el programa de escritorio, para el Dueño)."""
from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.views import View
from django.views.generic import TemplateView

from ..servicios import copias
from ..servicios.auditoria import auditar
from .base import AccesoMixin


class SoloEscritorioMixin(AccesoMixin):
    """Solo el Dueño, y solo si el sistema corre como programa de escritorio (SQLite).
    En la versión online las copias las hace el servidor de la base, no la app."""
    permission_required = "taller.ver_reportes"

    def dispatch(self, request, *args, **kwargs):
        """Solo responde en el programa de escritorio."""
        if not copias.disponible():
            raise Http404("Las copias de seguridad son del programa de escritorio.")
        return super().dispatch(request, *args, **kwargs)


class CopiasView(SoloEscritorioMixin, TemplateView):
    """Lista las copias de seguridad."""
    template_name = "taller/sistema/copias.html"

    def get_context_data(self, **kwargs):
        """Agrega las copias, la carpeta y cuántas se guardan."""
        return super().get_context_data(**kwargs, copias=copias.listar(), carpeta=copias.carpeta(),
                                        conservar=copias.COPIAS_A_CONSERVAR)


class HacerCopiaView(SoloEscritorioMixin, View):
    """Hace una copia de seguridad en el momento."""
    http_method_names = ["post"]

    def post(self, request):
        """Hace la copia y la registra en la auditoría."""
        try:
            archivo = copias.hacer_copia("manual")
        except (copias.CopiaError, OSError) as error:
            messages.error(request, f"No se pudo hacer la copia: {error}")
        else:
            auditar(request, "COPIA_SEGURIDAD", f"Copia manual {archivo.name}")
            messages.success(request, f"Copia hecha: {archivo.name}")
        return redirect("copias")


class DescargarCopiaView(SoloEscritorioMixin, View):
    """Bajar una copia (por ejemplo, para guardarla en un pendrive)."""

    def get(self, request, nombre):
        """Devuelve el archivo de la copia para bajarlo."""
        archivo = copias.buscar(nombre)
        if archivo is None:
            raise Http404("No existe esa copia.")
        auditar(request, "COPIA_SEGURIDAD", f"Descarga de {archivo.name}")
        return FileResponse(open(archivo, "rb"), as_attachment=True, filename=archivo.name)
