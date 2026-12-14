"""
CLASES BASE de los controladores. CONTROLADOR (en Django se llaman "views", ojo con la confusión de nombres).
Cada vista recibe el request, usa el Modelo y elige qué template mostrar.

Usamos "vistas genéricas basadas en clases": Django ya trae resuelto el ABM.
  ListView   -> listado        (consulta)
  CreateView -> alta
  UpdateView -> modificación
  (no hay DeleteView: nada se borra. Las "bajas" son lógicas, ver BajaBase)
  DetailView -> ver un registro (cuenta del cliente, remito)

Seguridad:
  LoginRequiredMixin -> solo usuarios logueados (si no, al login). Lo usa el panel.
  AccesoMixin        -> además, el usuario necesita el permiso
                        (ej. "taller.delete_cliente"). Así funcionan los roles.
"""

from django.contrib import messages
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied
from django.db.models import DateTimeField, DecimalField, ExpressionWrapper, F, Q
from django.shortcuts import get_object_or_404, redirect
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, FormView, ListView, UpdateView

from ..forms import BajaForm
from ..models import VentaItem
from ..servicios.auditoria import auditar
from ..servicios.excel import respuesta_excel

# cantidad * precio, calculado por la base de datos (para sumar importes con Sum()).
# cantidad * precio, calculado por la base de datos (para sumar importes con Sum()).
SUBTOTAL = ExpressionWrapper(F("cantidad") * F("precio_unitario"),
                             output_field=DecimalField(max_digits=14, decimal_places=2))


def vigentes():
    """Renglones de ventas NO anuladas. Todas las sumas (deuda, vendido, reportes) parten de acá:
    una venta anulada sigue en la base para el historial, pero ya no cuenta."""
    return VentaItem.objects.filter(venta__anulada_el__isnull=True)


def volver_seguro(request, defecto):
    """A dónde volver después de una acción (?volver=...). Solo se aceptan direcciones de este
    mismo sitio: si no, alguien podría armar un link que, tras cobrar, lleve a una página falsa."""
    url = request.POST.get("volver") or request.GET.get("volver")
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return defecto


class AccesoMixin(PermissionRequiredMixin):
    """Si no inició sesión -> al login. Si inició sesión pero su rol no tiene
    el permiso -> página 403 ("No tenés permiso")."""

    def handle_no_permission(self):
        """Sin sesión, lleva al login; con sesión y sin permiso, error 403."""
        if not self.request.user.is_authenticated:
            return redirect_to_login(self.request.get_full_path(), self.get_login_url())
        raise PermissionDenied


class ConPermiso(AccesoMixin):
    """Arma solo el nombre del permiso a partir del modelo y la acción.
    Ej.: model=Cliente, accion="delete"  ->  "taller.delete_cliente"."""
    accion = "view"

    def get_permission_required(self):
        """Arma el permiso según la acción y el modelo (ej. taller.add_venta)."""
        return [f"taller.{self.accion}_{self.model._meta.model_name}"]


class ListadoBase(ConPermiso, ListView):
    """Listado genérico. Cada hijo define solo lo que necesita:
      campos_busqueda -> buscador (?q=)
      campo_fecha     -> filtro por rango de fechas (?desde=2026-01-01&hasta=2026-01-31)
      columnas_excel  -> botón "Excel" (?formato=xlsx): exporta TODO lo filtrado, no solo la página.
                         Lista de (título, función(registro) -> valor). Solo con permiso ver_reportes.
    El paginado, la baja lógica y los permisos ya vienen resueltos."""
    paginate_by = 15
    campos_busqueda = []
    campo_fecha = None
    columnas_excel = []

    def rango_fechas(self):
        """Lee las fechas desde y hasta de la URL."""
        return parse_date(self.request.GET.get("desde") or ""), parse_date(self.request.GET.get("hasta") or "")

    def tiene_baja_logica(self):
        """True si el modelo usa baja lógica."""
        return any(f.name == "activo" for f in self.model._meta.get_fields())

    def ver_bajas(self):
        """True si se pidió ver los dados de baja."""
        return self.request.GET.get("bajas") == "1"

    def get_queryset(self):
        """Aplica los filtros de activos, búsqueda y fechas."""
        qs = super().get_queryset()
        if self.tiene_baja_logica():
            # Por defecto solo los activos; con ?bajas=1, los dados de baja.
            qs = qs.filter(activo=not self.ver_bajas())
        q = self.request.GET.get("q", "").strip()
        if q and self.campos_busqueda:
            filtro = Q()
            for campo in self.campos_busqueda:
                filtro |= Q(**{f"{campo}__icontains": q})
            qs = qs.filter(filtro).distinct()
        if self.campo_fecha:
            # Si el campo tiene hora (DateTimeField) se compara solo la fecha.
            es_fecha_hora = isinstance(self.model._meta.get_field(self.campo_fecha), DateTimeField)
            campo = f"{self.campo_fecha}__date" if es_fecha_hora else self.campo_fecha
            desde, hasta = self.rango_fechas()
            if desde:
                qs = qs.filter(**{f"{campo}__gte": desde})
            if hasta:
                qs = qs.filter(**{f"{campo}__lte": hasta})
        return qs

    def para_exportar(self, registros):
        """Cada hijo puede completar los registros antes de exportarlos (ej.: estado de pago)."""
        return registros

    def get(self, request, *args, **kwargs):
        """Muestra el listado o, si se pidió, lo exporta a Excel."""
        if request.GET.get("formato") == "xlsx" and self.columnas_excel:
            if not request.user.has_perm("taller.ver_reportes"):
                raise PermissionDenied
            registros = self.para_exportar(list(self.get_queryset()))
            nombre = str(self.model._meta.verbose_name_plural)
            auditar(request, "EXPORTAR", f"Excel de {nombre}: {len(registros)} filas")
            return respuesta_excel(nombre.replace(" ", "-"), nombre.capitalize(), self.columnas_excel, registros)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        """Agrega a la pantalla los filtros y los permisos de los botones."""
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "")
        # Para mostrar u ocultar botones según el rol del usuario.
        nombre = self.model._meta.model_name
        user = self.request.user
        ctx["puede_crear"] = user.has_perm(f"taller.add_{nombre}")
        ctx["puede_editar"] = user.has_perm(f"taller.change_{nombre}")
        ctx["puede_borrar"] = user.has_perm(f"taller.delete_{nombre}")
        ctx["con_bajas"] = self.tiene_baja_logica()
        ctx["ver_bajas"] = self.ver_bajas()
        ctx["con_fechas"] = bool(self.campo_fecha)
        ctx["desde"], ctx["hasta"] = (self.request.GET.get("desde", ""), self.request.GET.get("hasta", ""))
        ctx["puede_exportar"] = bool(self.columnas_excel) and user.has_perm("taller.ver_reportes")
        return ctx


class FormularioBase(ConPermiso, SuccessMessageMixin):
    """Alta y modificación comparten el mismo template (taller/comunes/form.html)."""
    template_name = "taller/comunes/form.html"
    titulo = ""

    def get_context_data(self, **kwargs):
        """Agrega el título y la dirección para volver."""
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = self.titulo
        ctx["volver"] = self.success_url
        return ctx


class AuditadoMixin:
    """Deja asentada en la auditoría cada alta o modificación hecha con las clases base.
    Cada vista puede cambiar la acción o el detalle (CompraCreate usa "NUEVA_COMPRA")."""
    accion_auditoria = ""

    def detalle_auditoria(self):
        """Texto que queda en la auditoría."""
        return f"{self.model._meta.verbose_name.capitalize()}: {self.object}"

    def form_valid(self, form):
        """Guarda y registra la acción en la auditoría."""
        respuesta = super().form_valid(form)
        auditar(self.request, self.accion_auditoria, self.detalle_auditoria())
        return respuesta


class AltaBase(AuditadoMixin, FormularioBase, CreateView):
    """Pantalla genérica de alta, con permiso y auditoría."""
    accion = "add"
    accion_auditoria = "ALTA"


class ModificacionBase(AuditadoMixin, FormularioBase, UpdateView):
    """Pantalla genérica de modificación, con permiso y auditoría."""
    accion = "change"
    accion_auditoria = "MODIFICACION"


class BajaBase(ConPermiso, FormView):
    """Baja LÓGICA: no borra la fila, la marca como inactiva con usuario, fecha y motivo.
    Deja de aparecer en listados y para elegir en ventas o compras nuevas, pero sigue en la
    base y en el historial. Se puede reactivar. Usa el permiso "delete_<modelo>"."""
    accion = "delete"
    form_class = BajaForm
    template_name = "taller/comunes/baja.html"
    success_url = None

    def dispatch(self, request, *args, **kwargs):
        """Busca el registro antes de atender el pedido."""
        self.object = get_object_or_404(self.model, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def impedimento(self):
        """Devuelve un texto si no se puede dar de baja; cada hijo puede sumar reglas."""
        return None

    def aviso(self):
        """Advertencia que se muestra antes de dar de baja (vacía por defecto)."""
        return ""

    def get(self, request, *args, **kwargs):
        """Muestra la confirmación, salvo que ya esté dado de baja."""
        if not self.object.activo:
            messages.error(request, f"{self.object} ya estaba dado de baja.")
            return redirect(self.success_url)
        problema = self.impedimento()
        if problema:
            messages.error(request, problema)
            return redirect(self.success_url)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        """Agrega el registro, el aviso y la dirección para volver."""
        ctx = super().get_context_data(**kwargs)
        ctx.update(object=self.object, aviso=self.aviso(), volver=self.success_url,
                   tipo=self.model._meta.verbose_name)
        return ctx

    def form_valid(self, form):
        """Da de baja con el motivo y lo registra en la auditoría."""
        problema = self.impedimento()
        if problema:
            messages.error(self.request, problema)
        elif self.object.activo:
            self.object.dar_de_baja(self.request.user, form.cleaned_data["motivo"])
            auditar(self.request, "BAJA", f"{self.model._meta.verbose_name.capitalize()}: {self.object} "
                                          f"({form.cleaned_data['motivo']})")
            messages.success(self.request, f"{self.object} dado de baja. Podés reactivarlo desde \"Ver dados de baja\".")
        return redirect(self.success_url)


class ReactivarBase(ConPermiso, View):
    """Reactiva un registro dado de baja (por POST)."""
    accion = "delete"
    success_url = None

    def post(self, request, pk):
        """Reactiva el registro y lo registra en la auditoría."""
        objeto = get_object_or_404(self.model, pk=pk)
        if not objeto.activo:
            objeto.reactivar()
            auditar(request, "REACTIVACION", f"{self.model._meta.verbose_name.capitalize()}: {objeto}")
            messages.success(request, f"{objeto} reactivado.")
        return redirect(self.success_url)
