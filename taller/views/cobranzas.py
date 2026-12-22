"""A quién cobrar: deudores ordenados por antigüedad de la deuda, con recordatorio por WhatsApp."""
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import TemplateView

from ..models import Auditoria, Cliente
from ..servicios import cuenta_corriente as cc
from ..servicios import whatsapp
from ..servicios.auditoria import auditar
from .base import AccesoMixin


def marca_recordatorio(cliente):
    """Texto que identifica a un cliente en el detalle de la auditoría (para buscar su último recordatorio)."""
    return f"(cliente #{cliente.pk})"


class ACobrarView(AccesoMixin, TemplateView):
    """Deudores de la deuda más vieja a la más nueva, separados en tramos de 30 días."""
    permission_required = "taller.view_cliente"
    template_name = "taller/cobranzas/lista.html"

    def get_context_data(self, **kwargs):
        """Arma la lista, los totales por tramo y la fecha del último recordatorio de cada cliente."""
        ctx = super().get_context_data(**kwargs)
        lista, totales = cc.a_cobrar()
        tramo = self.request.GET.get("tramo", "")
        if tramo in totales:
            lista = [f for f in lista if f["tramos"][tramo] > 0]
        recordatorios = (Auditoria.objects.filter(accion="RECORDATORIO").order_by("-fecha")
                         .values_list("detalle", "fecha"))
        ultimo = {}
        for detalle, fecha in recordatorios:  # del más nuevo al más viejo: queda el último de cada cliente
            inicio = detalle.rfind("(cliente #")
            if inicio >= 0:
                ultimo.setdefault(detalle[inicio:], fecha)
        for fila in lista:
            fila["recordado"] = ultimo.get(marca_recordatorio(fila["cliente"]))
            fila["por_tramo"] = [fila["tramos"][clave] for clave, *_ in cc.TRAMOS]
        ctx.update(filas=lista, totales=[(clave, titulo, totales[clave]) for clave, titulo, *_ in cc.TRAMOS],
                   total=sum(totales.values(), cc.CERO), tramo=tramo,
                   puede_recordar=self.request.user.has_perm("taller.add_pago"))
        return ctx


class RecordarView(AccesoMixin, View):
    """Anota el recordatorio en la auditoría y abre WhatsApp con el mensaje ya escrito."""
    permission_required = "taller.add_pago"

    def get(self, request, pk):
        """Registra el recordatorio y redirige a WhatsApp."""
        cliente = get_object_or_404(Cliente.objects.activos(), pk=pk)
        cuenta = cc.cuenta_de(cliente)
        desde = next((f["desde"] for f in cc.a_cobrar()[0] if f["cliente"].pk == cliente.pk), None)
        texto = whatsapp.texto_recordatorio(cliente, cuenta.deuda, desde, whatsapp.url_estado(request, cliente))
        auditar(request, "RECORDATORIO", f"Recordatorio por WhatsApp a {cliente.nombre} {marca_recordatorio(cliente)}")
        return redirect(whatsapp.link(texto, cliente.telefono))
