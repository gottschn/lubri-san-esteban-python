"""Pagos: listado, alta (parcial o total) y anulación."""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import FormView

from ..forms import AnulacionForm, PagoForm
from ..models import Pago
from ..servicios import cuenta_corriente as cc
from ..servicios.auditoria import auditar
from ..servicios.excel import Pesos
from ..servicios.formato import pesos
from .base import AltaBase, ConPermiso, ListadoBase, volver_seguro


class PagoList(ListadoBase):
    """Listado de pagos."""
    model = Pago
    template_name = "taller/pagos/lista.html"
    campos_busqueda = ["cliente__nombre", "observacion"]
    campo_fecha = "fecha"
    columnas_excel = [("Fecha", lambda p: p.fecha), ("Cliente", lambda p: p.cliente.nombre), ("Monto", lambda p: Pesos(p.monto)),
                      ("Medio", lambda p: p.get_medio_display()), ("Aplicado a", lambda p: f"Venta #{p.venta_id}" if p.venta_id else ""),
                      ("Observación", lambda p: p.observacion),
                      ("Registró", lambda p: p.registrado_por.username if p.registrado_por else ""),
                      ("Anulado", lambda p: "Sí" if p.anulada else "")]

    def get_queryset(self):
        """Pagos vigentes o anulados, según el filtro."""
        qs = super().get_queryset().select_related("cliente", "venta", "registrado_por")
        if self.request.GET.get("estado") == "anuladas":
            return qs.filter(anulada_el__isnull=False)
        return qs

    def get_context_data(self, **kwargs):
        """Agrega el filtro de estado."""
        ctx = super().get_context_data(**kwargs)
        ctx["estado"] = self.request.GET.get("estado", "")
        return ctx


class PagoCreate(AltaBase):
    """Registrar plata que entrega un cliente. Puede ser parcial, cubrir varias ventas o dejar
    saldo a favor: cómo se reparte lo calcula cuenta_corriente.py."""
    model = Pago
    form_class = PagoForm
    titulo = "Registrar pago"
    accion_auditoria = "NUEVO_PAGO"

    def get_initial(self):
        """Completa cliente, venta y monto si vienen en la URL."""
        inicial = super().get_initial()
        for campo in ("cliente", "venta", "monto"):
            if self.request.GET.get(campo):
                inicial[campo] = self.request.GET[campo]
        return inicial

    def get_context_data(self, **kwargs):
        """Agrega la venta que se está cobrando, si hay."""
        ctx = super().get_context_data(**kwargs)
        venta_id = self.request.GET.get("venta") or self.request.POST.get("venta")
        if venta_id and str(venta_id).isdigit():
            ctx["nota"] = f"Se aplica primero a la venta #{venta_id}. Si sobra, cubre otras deudas o queda a favor."
        ctx["volver"] = volver_seguro(self.request, reverse("pago_list"))
        return ctx

    def get_success_url(self):
        """Vuelve a la cuenta del cliente."""
        return volver_seguro(self.request, reverse("cliente_detalle", args=[self.object.cliente_id]))

    def detalle_auditoria(self):
        """Detalle del pago para la auditoría."""
        p = self.object
        destino = f" (venta #{p.venta_id})" if p.venta_id else ""
        return f"Pago de {p.cliente} por {pesos(p.monto)} en {p.get_medio_display().lower()}{destino}"

    def form_valid(self, form):
        """Guarda el pago con el usuario que lo registró."""
        form.instance.registrado_por = self.request.user
        return super().form_valid(form)

    def get_success_message(self, cleaned_data):
        """Mensaje con la deuda o el saldo a favor que quedó."""
        cuenta = cc.cuenta_de(self.object.cliente)
        if cuenta.deuda:
            resto = f"Todavía debe {pesos(cuenta.deuda)}."
        elif cuenta.a_favor:
            resto = f"Queda {pesos(cuenta.a_favor)} a favor del cliente."
        else:
            resto = "No debe nada."
        return f"Pago de {pesos(self.object.monto)} registrado. {resto}"


class PagoAnular(ConPermiso, FormView):
    """Un pago no se borra: se anula con motivo (ej.: se cargó dos veces, rebotó la transferencia)
    y deja de contar. La deuda del cliente se recalcula sola. Usa el permiso "delete_pago"."""
    model = Pago
    accion = "delete"
    form_class = AnulacionForm
    template_name = "taller/pagos/anular.html"

    def dispatch(self, request, *args, **kwargs):
        """Busca el pago antes de atender el pedido."""
        self.pago = get_object_or_404(Pago.objects.select_related("cliente"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        """Muestra la confirmación, salvo que ya esté anulado."""
        if self.pago.anulada:
            messages.error(request, "Ese pago ya estaba anulado.")
            return redirect("pago_list")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        """Agrega el pago a la pantalla."""
        ctx = super().get_context_data(**kwargs)
        ctx["pago"] = self.pago
        return ctx

    def form_valid(self, form):
        """Anula el pago con su motivo y lo registra en la auditoría."""
        p = self.pago
        marcados = Pago.objects.filter(pk=p.pk, anulada_el__isnull=True).update(
            anulada_el=timezone.now(), anulada_por=self.request.user, motivo_anulacion=form.cleaned_data["motivo"])
        if marcados:
            auditar(self.request, "ANULAR_PAGO", f"Pago #{p.pk} de {p.cliente} por {pesos(p.monto)}: "
                                                 f"{form.cleaned_data['motivo']}")
            messages.success(self.request, f"Pago anulado. {p.cliente} vuelve a deber "
                                           f"{pesos(cc.cuenta_de(p.cliente).deuda)}.")
        else:
            messages.error(self.request, "Ese pago ya estaba anulado.")
        return redirect("cliente_detalle", pk=p.cliente_id)
