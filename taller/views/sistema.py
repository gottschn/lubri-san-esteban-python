"""Sistema: copias de seguridad de la base (solo en el programa de escritorio, para el Dueño)."""
from django.contrib import messages
from django.contrib.auth.models import User
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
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
        extra = copias.carpeta_extra()
        return super().get_context_data(**kwargs, copias=copias.listar(), carpeta=copias.carpeta(),
                                        conservar=copias.COPIAS_A_CONSERVAR, carpeta_extra=extra,
                                        extra_disponible=bool(extra and extra.is_dir()))


class HacerCopiaView(SoloEscritorioMixin, View):
    """Hace una copia de seguridad en el momento."""
    http_method_names = ["post"]

    def post(self, request):
        """Hace la copia y la registra en la auditoría."""
        try:
            archivo, problema = copias.copia_completa("manual")
        except (copias.CopiaError, OSError) as error:
            messages.error(request, f"No se pudo hacer la copia: {error}")
        else:
            auditar(request, "COPIA_SEGURIDAD", f"Copia manual {archivo.name}")
            messages.success(request, f"Copia hecha: {archivo.name}")
            if problema:
                messages.warning(request, problema)
        return redirect("copias")


class CarpetaExtraView(SoloEscritorioMixin, View):
    """Elegir la carpeta extra (Google Drive o pendrive) donde se guarda otra copia de cada copia."""
    http_method_names = ["post"]

    def post(self, request):
        """Guarda la carpeta (vacía = no copiar afuera) y lo registra en la auditoría."""
        try:
            extra = copias.elegir_carpeta_extra(request.POST.get("carpeta", ""))
        except (copias.CopiaError, OSError) as error:
            messages.error(request, str(error))
            return redirect("copias")
        if extra:
            auditar(request, "COPIA_SEGURIDAD", f"Carpeta extra de copias: {extra}")
            archivo, problema = copias.copia_completa("manual")
            messages.success(request, f"Desde ahora cada copia se guarda también en {extra}. "
                                      f"Ya se guardó la primera: {archivo.name}")
            if problema:
                messages.warning(request, problema)
        else:
            auditar(request, "COPIA_SEGURIDAD", "Se dejó de copiar a una carpeta extra")
            messages.success(request, "Las copias se guardan solo en esta PC.")
        return redirect("copias")


class RestaurarCopiaView(SoloEscritorioMixin, View):
    """Volver a una copia: primero pide confirmar, después reemplaza la base."""
    template_name = "taller/sistema/restaurar.html"

    def dispatch(self, request, *args, **kwargs):
        """Busca la copia antes de atender el pedido."""
        if copias.disponible():
            self.copia = copias.buscar(kwargs["nombre"])
            if self.copia is None:
                raise Http404("No existe esa copia.")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, nombre):
        """Muestra qué va a pasar y pide confirmar."""
        return render(request, self.template_name, {"copia": self.copia, "fecha": copias.fecha_de(self.copia)})

    def post(self, request, nombre):
        """Guarda la base actual, la reemplaza por la copia y cierra la sesión."""
        if request.POST.get("confirmo") != "si":
            messages.error(request, "Para volver a la copia hay que tildar la confirmación.")
            return redirect("copia_restaurar", nombre=nombre)
        usuario_id, nombre_usuario = request.user.pk, request.user.username
        try:
            resguardo = copias.restaurar(self.copia)
        except (copias.CopiaError, OSError) as error:
            messages.error(request, f"No se pudo volver a la copia: {error}")
            return redirect("copias")
        # La base ahora es la de la copia: el usuario puede no existir en ella, y su sesión tampoco.
        quien = User.objects.filter(pk=usuario_id, username=nombre_usuario).first()
        auditar(None, "COPIA_SEGURIDAD", f"Vuelta a la copia {self.copia.name} hecha por {nombre_usuario}. "
                                         f"Lo de antes quedó en {resguardo.name}", usuario=quien)
        request.session.flush()
        return render(request, "taller/sistema/restaurada.html", {"copia": self.copia, "resguardo": resguardo})


class DescargarCopiaView(SoloEscritorioMixin, View):
    """Bajar una copia (por ejemplo, para guardarla en un pendrive)."""

    def get(self, request, nombre):
        """Devuelve el archivo de la copia para bajarlo."""
        archivo = copias.buscar(nombre)
        if archivo is None:
            raise Http404("No existe esa copia.")
        auditar(request, "COPIA_SEGURIDAD", f"Descarga de {archivo.name}")
        return FileResponse(open(archivo, "rb"), as_attachment=True, filename=archivo.name)
