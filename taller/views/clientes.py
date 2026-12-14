"""Clientes: listado, cuenta corriente, alta/modificación (con límite de crédito y precios especiales) y baja lógica."""
from decimal import Decimal

from django import forms as dj_forms
from django.core.exceptions import PermissionDenied
from django.db.models import OuterRef, Subquery, Sum
from django.db.models.functions import Coalesce
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import DetailView

from ..forms import ClienteForm
from ..models import Cliente, PrecioCliente, Producto
from ..servicios import cuenta_corriente as cc
from ..servicios import whatsapp
from ..servicios.auditoria import auditar
from ..servicios.excel import Pesos, respuesta_excel
from ..servicios.formato import pesos, plata
from .base import AltaBase, BajaBase, ConPermiso, ListadoBase, ModificacionBase, ReactivarBase, vigentes


class ClienteList(ListadoBase):
    """Listado de clientes con bidones y deuda."""
    model = Cliente
    template_name = "taller/clientes/lista.html"
    campos_busqueda = ["nombre", "telefono", "direccion"]
    columnas_excel = [
        ("Cliente", lambda c: c.nombre), ("Tipo", lambda c: c.get_tipo_display()), ("Teléfono", lambda c: c.telefono),
        ("Dirección", lambda c: c.direccion), ("Bidones", lambda c: c.bidones),
        ("Entregado", lambda c: Pesos(c.entregado)), ("Cobrado", lambda c: Pesos(c.cobrado)),
        ("Saldo (+ debe / - a favor)", lambda c: Pesos(c.saldo)), ("Límite de crédito", lambda c: Pesos(c.limite_credito)),
    ]

    def get_queryset(self):
        """Clientes con sus bidones comprados y su saldo calculados."""
        # Totales por cliente calculados por la base de datos (annotate = una columna extra).
        bidones = (vigentes().filter(venta__cliente=OuterRef("pk")).values("venta__cliente")
                   .annotate(t=Sum("cantidad")).values("t"))
        return cc.anotar_saldos(super().get_queryset()).annotate(
            bidones=Coalesce(Subquery(bidones), 0)).order_by("nombre")  # con annotate hay que repetir el orden


class ClienteDetalle(ConPermiso, DetailView):
    """Cuenta corriente del cliente: todas sus entregas, lo cobrado y lo que debe
    (lo mismo que tenía cada hoja de cliente en el Excel). Con ?formato=xlsx la baja a Excel."""
    model = Cliente
    template_name = "taller/clientes/cuenta.html"

    def get(self, request, *args, **kwargs):
        """Muestra la cuenta del cliente o la exporta a Excel."""
        if request.GET.get("formato") == "xlsx":
            if not request.user.has_perm("taller.ver_reportes"):
                raise PermissionDenied
            self.object = self.get_object()
            movimientos = list(reversed(self.get_context_data()["movimientos"]))  # en orden de fecha
            auditar(request, "EXPORTAR", f"Excel de la cuenta corriente de {self.object}")
            columnas = [("Fecha", lambda m: m["fecha"]), ("Concepto", lambda m: m["detalle"]),
                        ("Debe", lambda m: Pesos(m["debe"]) if m["debe"] else None),
                        ("Haber", lambda m: Pesos(m["haber"]) if m["haber"] else None),
                        ("Saldo", lambda m: Pesos(m["saldo"]))]
            return respuesta_excel(f"cuenta-{self.object.nombre}".replace(" ", "-"), "Cuenta corriente",
                                   columnas, movimientos)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        """Arma la cuenta corriente: ventas, pagos y saldo."""
        ctx = super().get_context_data(**kwargs)
        cliente = self.object
        cuenta = cc.cuenta_de(cliente)
        ventas = cc.con_estado(cliente.ventas.select_related("cliente").prefetch_related("items__producto"))
        pagos = list(cliente.pagos.select_related("venta", "registrado_por"))

        # Cuenta corriente: ventas (debe) y pagos (haber) en orden, con el saldo que iba quedando.
        movimientos = [{"fecha": timezone.localtime(v.fecha).date(), "orden": 0, "detalle": f"Venta #{v.pk}",
                        "debe": v.total, "haber": None, "url": reverse("venta_remito", args=[v.pk])}
                       for v in ventas if not v.anulada]
        movimientos += [{"fecha": p.fecha, "orden": 1, "detalle": f"Pago ({p.get_medio_display().lower()})"
                         + (f" · {p.observacion}" if p.observacion else ""), "debe": None, "haber": p.monto}
                        for p in pagos if not p.anulada]
        movimientos.sort(key=lambda m: (m["fecha"], m["orden"]))
        saldo = Decimal("0")
        for m in movimientos:
            saldo += (m["debe"] or 0) - (m["haber"] or 0)
            m["saldo"] = saldo
        movimientos.reverse()  # lo más nuevo arriba

        limite = cliente.limite_credito
        ctx.update(
            ventas=ventas, pagos=pagos, movimientos=movimientos, cuenta=cuenta,
            entregado=plata(cuenta.total_ventas), cobrado=plata(cuenta.total_pagos),
            deuda=plata(cuenta.deuda), a_favor=plata(cuenta.a_favor), limite=limite,
            disponible=plata(limite - cuenta.deuda) if limite else None,
            por_producto=vigentes().filter(venta__cliente=cliente).values("producto__nombre")
                                   .annotate(cant=Sum("cantidad")).order_by("-cant"),
            puede_cobrar=self.request.user.has_perm("taller.add_pago"),
            puede_anular_pago=self.request.user.has_perm("taller.delete_pago"),
            whatsapp_url=whatsapp.link(whatsapp.texto_cuenta(cliente, cuenta, ventas,
                                                             whatsapp.url_estado(self.request, cliente)),
                                       cliente.telefono),
            url_estado=whatsapp.url_estado(self.request, cliente),
            precios_especiales=[p for p in cliente.precios.select_related("producto") if p.precio],
        )
        return ctx


class CreditoMixin:
    """El límite de crédito solo lo ve y lo cambia quien tiene permiso (el Dueño):
    si no, un empleado podría subirle el cupo a un cliente."""

    def get_form(self, form_class=None):
        """Oculta el límite de crédito a quien no tiene permiso."""
        form = super().get_form(form_class)
        if not self.request.user.has_perm("taller.gestionar_credito"):
            form.fields.pop("limite_credito", None)
        return form


class PreciosMixin:
    """Agrega al formulario del cliente un precio especial por cada producto que se vende
    (vacío = precio de lista). Solo para quien puede cambiar precios (el Dueño)."""

    def puede_precios(self):
        """True si el usuario puede cambiar precios."""
        return self.request.user.has_perm("taller.change_producto")

    def productos_con_precio(self):
        """Productos activos que se venden."""
        return Producto.objects.activos().filter(precio_venta__isnull=False)

    def get_form(self, form_class=None):
        """Agrega un campo de precio especial por producto."""
        form = super().get_form(form_class)
        if self.puede_precios():
            actuales = {p.producto_id: p.precio for p in self.object.precios.all()} if self.object else {}
            for producto in self.productos_con_precio():
                form.fields[f"precio_{producto.pk}"] = dj_forms.DecimalField(
                    label=f"Precio especial: {producto}", required=False, min_value=Decimal("0.01"),
                    max_digits=10, decimal_places=2, initial=actuales.get(producto.pk),
                    help_text=f"Vacío = precio de lista ({pesos(producto.precio_venta)})",
                    widget=dj_forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01",
                                                       "placeholder": f"Lista: {pesos(producto.precio_venta)}"}))
        return form

    def form_valid(self, form):
        """Guarda los precios especiales y los registra en la auditoría."""
        respuesta = super().form_valid(form)
        if self.puede_precios():
            for producto in self.productos_con_precio():
                nuevo = form.cleaned_data.get(f"precio_{producto.pk}")
                precio, creado = PrecioCliente.objects.get_or_create(cliente=self.object, producto=producto,
                                                                     defaults={"precio": nuevo})
                anterior = None if creado else precio.precio
                if not creado and anterior != nuevo:
                    precio.precio = nuevo
                    precio.save(update_fields=["precio", "actualizado_el"])
                if anterior != nuevo:
                    auditar(self.request, "PRECIO_CLIENTE",
                            f"{self.object}: {producto.nombre} {pesos(nuevo) if nuevo else 'precio de lista'}"
                            f" (antes {pesos(anterior) if anterior else 'lista'})")
        return respuesta


class ClienteCreate(PreciosMixin, CreditoMixin, AltaBase):
    """Alta de clientes."""
    model = Cliente
    form_class = ClienteForm
    success_url = reverse_lazy("cliente_list")
    success_message = "Cliente creado."
    titulo = "Nuevo cliente"


class ClienteUpdate(PreciosMixin, CreditoMixin, ModificacionBase):
    """Modificación de clientes."""
    model = Cliente
    form_class = ClienteForm
    success_url = reverse_lazy("cliente_list")
    success_message = "Cliente actualizado."
    titulo = "Editar cliente"


class ClienteBaja(BajaBase):
    """Baja lógica de clientes."""
    model = Cliente
    success_url = reverse_lazy("cliente_list")

    def aviso(self):
        """Avisa si el cliente todavía debe plata."""
        deuda = cc.cuenta_de(self.object).deuda
        if deuda:
            return (f"Este cliente debe {pesos(deuda)}. La deuda sigue registrada y se ve en el panel; "
                    f"solo deja de aparecer para ventas nuevas.")
        return ""


class ClienteReactivar(ReactivarBase):
    """Reactivación de clientes."""
    model = Cliente
    success_url = reverse_lazy("cliente_list")
