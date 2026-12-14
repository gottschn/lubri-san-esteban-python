"""Auditoría: quién hizo qué y cuándo (solo lectura, para el dueño)."""




from ..models import Auditoria
from ..servicios.auditoria import ACCIONES
from .base import ListadoBase


class AuditoriaList(ListadoBase):
    """Quién hizo qué y cuándo. Solo lectura, para el Dueño (permiso view_auditoria)."""
    model = Auditoria
    template_name = "taller/auditoria/lista.html"
    paginate_by = 30
    campos_busqueda = ["detalle", "usuario__username", "ip"]
    campo_fecha = "fecha"
    columnas_excel = [("Fecha y hora", lambda r: r.fecha), ("Usuario", lambda r: r.usuario.username if r.usuario else ""),
                      ("Acción", lambda r: ACCIONES.get(r.accion, r.accion)), ("Detalle", lambda r: r.detalle),
                      ("IP", lambda r: r.ip or "")]

    def get_queryset(self):
        """Registros de auditoría, filtrados por acción si se pidió."""
        qs = super().get_queryset().select_related("usuario")
        if self.request.GET.get("accion") in ACCIONES:
            qs = qs.filter(accion=self.request.GET["accion"])
        return qs

    def get_context_data(self, **kwargs):
        """Agrega la lista de acciones para el filtro."""
        ctx = super().get_context_data(**kwargs)
        ctx["acciones"] = ACCIONES
        ctx["accion"] = self.request.GET.get("accion", "")
        for registro in ctx["object_list"]:
            registro.accion_texto = ACCIONES.get(registro.accion, registro.accion)
        return ctx
