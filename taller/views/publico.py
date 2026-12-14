"""Páginas sin login: el estado de cuenta que se le manda al cliente por WhatsApp (link firmado)."""

from django.http import Http404
from django.utils import timezone
from django.views.generic import TemplateView

from ..models import Cliente
from ..servicios import cuenta_corriente as cc
from ..servicios import whatsapp
from ..servicios.formato import plata


class EstadoCuentaPublico(TemplateView):
    """Estado de cuenta de SOLO LECTURA que se le manda al cliente por WhatsApp. No pide login:
    el link va firmado y vence (ver whatsapp.py). Muestra solo lo que el cliente necesita saber:
    nada de usuarios, motivos internos ni datos de otros clientes."""
    template_name = "taller/publico/estado_cuenta.html"

    def get_context_data(self, **kwargs):
        """Busca al cliente por el link firmado y arma su estado de cuenta."""
        ctx = super().get_context_data(**kwargs)
        cliente_id = whatsapp.cliente_de_token(kwargs["token"])
        cliente = Cliente.objects.filter(pk=cliente_id, activo=True).first() if cliente_id else None
        if cliente is None:
            raise Http404("El link no es válido o venció.")
        cuenta = cc.cuenta_de(cliente)
        ventas = cc.con_estado(cliente.ventas.filter(anulada_el__isnull=True).prefetch_related("items__producto"))
        ctx.update(cliente=cliente, cuenta=cuenta, deuda=plata(cuenta.deuda), a_favor=plata(cuenta.a_favor),
                   pendientes=[v for v in ventas if v.saldo > 0],
                   pagos=cliente.pagos.filter(anulada_el__isnull=True)[:5], hoy=timezone.localdate())
        return ctx
