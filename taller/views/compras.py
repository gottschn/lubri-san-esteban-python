"""Compras: alta, corrección y anulación. Cada una mueve el stock con su movimiento."""

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import FormView

from ..forms import AnulacionForm, CompraForm
from ..models import Compra, MovimientoStock, StockInsuficiente
from ..servicios.auditoria import auditar
from ..servicios.excel import Pesos
from ..servicios.formato import pesos
from .base import AltaBase, ConPermiso, ListadoBase, ModificacionBase


class CompraList(ListadoBase):
    """Listado de compras."""
    model = Compra
    template_name = "taller/compras/lista.html"
    campos_busqueda = ["proveedor__nombre", "producto__nombre"]
    campo_fecha = "fecha"
    columnas_excel = [("N°", lambda c: c.pk), ("Fecha", lambda c: c.fecha), ("Proveedor", lambda c: c.proveedor.nombre),
                      ("Producto", lambda c: c.producto.nombre), ("Cantidad", lambda c: c.cantidad),
                      ("Precio c/u", lambda c: Pesos(c.precio_unitario)), ("Total", lambda c: Pesos(c.total)),
                      ("Anulada", lambda c: "Sí" if c.anulada else "")]

    def get_queryset(self):
        """Compras vigentes o anuladas, según el filtro."""
        qs = super().get_queryset().select_related("proveedor", "producto")
        if self.request.GET.get("estado") == "anuladas":
            return qs.filter(anulada_el__isnull=False)
        return qs

    def get_context_data(self, **kwargs):
        """Agrega el filtro de estado."""
        ctx = super().get_context_data(**kwargs)
        ctx["estado"] = self.request.GET.get("estado", "")
        return ctx


class CompraCreate(AltaBase):
    """Alta de compras."""
    model = Compra
    form_class = CompraForm
    success_url = reverse_lazy("compra_list")
    success_message = "Compra registrada. Se sumó al stock."
    titulo = "Nueva compra"
    accion_auditoria = "NUEVA_COMPRA"

    def detalle_auditoria(self):
        """Detalle de la compra para la auditoría."""
        c = self.object
        return f"Compra #{c.pk} a {c.proveedor}: {c.cantidad} {c.producto.nombre} por {pesos(c.total)}"

    def form_valid(self, form):
        """Guarda la compra y suma el stock, todo junto."""
        # transaction.atomic: o se guarda todo (compra + stock) o nada.
        with transaction.atomic():
            respuesta = super().form_valid(form)
            c = self.object
            c.producto.mover_stock(c.cantidad, MovimientoStock.COMPRA, usuario=self.request.user, compra=c,
                                   detalle=f"Compra a {c.proveedor}: {c.cantidad} u. por {pesos(c.total)}")
        return respuesta


class CompraUpdate(ModificacionBase):
    """Modificación de compras."""
    model = Compra
    form_class = CompraForm
    success_url = reverse_lazy("compra_list")
    success_message = "Compra actualizada. Se ajustó el stock."
    titulo = "Editar compra"
    accion_auditoria = "EDITAR_COMPRA"

    def detalle_auditoria(self):
        """Detalle de la compra modificada para la auditoría."""
        c = self.object
        return f"Compra #{c.pk} a {c.proveedor}: ahora {c.cantidad} {c.producto.nombre} por {pesos(c.total)}"

    def get_queryset(self):
        """Solo se editan compras vigentes."""
        return Compra.objects.filter(anulada_el__isnull=True)  # una compra anulada no se edita

    def form_valid(self, form):
        """Guarda los cambios y ajusta el stock por la diferencia."""
        anterior = Compra.objects.select_related("producto").get(pk=self.object.pk)
        nueva = form.instance
        try:
            with transaction.atomic():
                respuesta = super().form_valid(form)
                datos = dict(usuario=self.request.user, compra=nueva)
                if anterior.producto_id == nueva.producto_id:
                    # Mismo producto: se mueve solo la diferencia (comprar 100 -> 120 suma 20).
                    nueva.producto.mover_stock(nueva.cantidad - anterior.cantidad, MovimientoStock.EDICION_COMPRA,
                                               detalle=f"Corrección de compra: de {anterior.cantidad} a {nueva.cantidad} u.",
                                               **datos)
                else:
                    anterior.producto.mover_stock(-anterior.cantidad, MovimientoStock.EDICION_COMPRA,
                                                  detalle=f"Compra pasada a {nueva.producto.nombre}", **datos)
                    nueva.producto.mover_stock(nueva.cantidad, MovimientoStock.EDICION_COMPRA,
                                               detalle=f"Compra pasada desde {anterior.producto.nombre}", **datos)
        except StockInsuficiente as e:
            # Si parte de esa compra ya se vendió, no se puede achicar por debajo de lo vendido.
            form.add_error(None, f"No se puede modificar así: parte de esta compra ya se vendió. {e}")
            return self.form_invalid(form)
        return respuesta


class CompraAnular(ConPermiso, FormView):
    """Una compra no se borra: se anula con motivo, sus unidades se descuentan del stock
    (con su movimiento) y deja de sumar en lo comprado. Usa el permiso "delete_compra"."""
    model = Compra
    accion = "delete"
    form_class = AnulacionForm
    template_name = "taller/compras/anular.html"

    def dispatch(self, request, *args, **kwargs):
        """Busca la compra antes de atender el pedido."""
        self.compra = get_object_or_404(Compra.objects.select_related("producto", "proveedor"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        """Muestra la confirmación, salvo que ya esté anulada."""
        if self.compra.anulada:
            messages.error(request, "Esa compra ya estaba anulada.")
            return redirect("compra_list")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        """Agrega la compra a la pantalla."""
        ctx = super().get_context_data(**kwargs)
        ctx["compra"] = self.compra
        return ctx

    def form_valid(self, form):
        """Anula la compra y descuenta el stock, si alcanza."""
        c = self.compra
        try:
            with transaction.atomic():
                marcadas = Compra.objects.filter(pk=c.pk, anulada_el__isnull=True).update(
                    anulada_el=timezone.now(), anulada_por=self.request.user,
                    motivo_anulacion=form.cleaned_data["motivo"])
                if marcadas:
                    c.producto.mover_stock(-c.cantidad, MovimientoStock.ANULACION_COMPRA, usuario=self.request.user,
                                           compra=c, detalle=f"Anulación compra a {c.proveedor} del {c.fecha:%d/%m/%Y}: "
                                                             f"{form.cleaned_data['motivo']}")
        except StockInsuficiente as e:
            # Si parte de la compra ya se vendió, no se puede anular (la transacción se deshace).
            messages.error(self.request, f"No se puede anular: parte de esta compra ya se vendió. {e}")
            return redirect("compra_list")
        if marcadas:
            auditar(self.request, "ANULAR_COMPRA", f"Compra #{c.pk} a {c.proveedor}: {form.cleaned_data['motivo']}")
            messages.success(self.request, "Compra anulada. Sus unidades se descontaron del stock.")
        else:
            messages.error(self.request, "Esa compra ya estaba anulada.")
        return redirect("compra_list")
