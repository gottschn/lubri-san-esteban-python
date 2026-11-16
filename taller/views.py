"""
CONTROLADOR (en Django se llaman "views", ojo con la confusión de nombres).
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
from datetime import date, datetime, time
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Min, Q, Sum
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.formats import number_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import (CreateView, DetailView, FormView, ListView, TemplateView,
                                  UpdateView)

from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.models import User
from django.db.models import OuterRef, Subquery
from django.db.models.functions import Coalesce

from . import cuenta_corriente as cc
from .auditoria import ACCIONES, auditar
from .forms import (AnulacionForm, BajaForm, ClienteForm, CompraForm, PagoForm, ProductoForm, ProveedorForm,
                    UsuarioClaveForm, UsuarioCrearForm, UsuarioEditarForm, VentaForm, VentaItemFormSet)
from .models import (Auditoria, Cliente, Compra, MovimientoStock, Pago, Producto, Proveedor, StockInsuficiente,
                     Venta, VentaItem)

DOS = Decimal("0.01")
# cantidad * precio, calculado por la base de datos (para sumar importes con Sum()).
SUBTOTAL = ExpressionWrapper(F("cantidad") * F("precio_unitario"),
                             output_field=DecimalField(max_digits=14, decimal_places=2))


def vigentes():
    """Renglones de ventas NO anuladas. Todas las sumas (deuda, vendido, reportes) parten de acá:
    una venta anulada sigue en la base para el historial, pero ya no cuenta."""
    return VentaItem.objects.filter(venta__anulada_el__isnull=True)


def plata(valor):
    """Importe con 2 decimales (las sumas de SQLite pueden volver como entero)."""
    return Decimal(valor or 0).quantize(DOS)


def pesos(valor):
    """Importe formateado para mensajes: 1322500 -> '$ 1.322.500,00'."""
    return "$ " + number_format(plata(valor), 2, force_grouping=True)


def volver_seguro(request, defecto):
    """A dónde volver después de una acción (?volver=...). Solo se aceptan direcciones de este
    mismo sitio: si no, alguien podría armar un link que, tras cobrar, lleve a una página falsa."""
    url = request.POST.get("volver") or request.GET.get("volver")
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return url
    return defecto


# ---------- Clases base reutilizables ----------

class AccesoMixin(PermissionRequiredMixin):
    """Si no inició sesión -> al login. Si inició sesión pero su rol no tiene
    el permiso -> página 403 ("No tenés permiso")."""

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return redirect_to_login(self.request.get_full_path(), self.get_login_url())
        raise PermissionDenied


class ConPermiso(AccesoMixin):
    """Arma solo el nombre del permiso a partir del modelo y la acción.
    Ej.: model=Cliente, accion="delete"  ->  "taller.delete_cliente"."""
    accion = "view"

    def get_permission_required(self):
        return [f"taller.{self.accion}_{self.model._meta.model_name}"]


class ListadoBase(ConPermiso, ListView):
    """Listado con buscador. Cada hijo define en qué campos buscar."""
    paginate_by = 15
    campos_busqueda = []

    def tiene_baja_logica(self):
        return any(f.name == "activo" for f in self.model._meta.get_fields())

    def ver_bajas(self):
        return self.request.GET.get("bajas") == "1"

    def get_queryset(self):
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
        return qs

    def get_context_data(self, **kwargs):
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
        return ctx


class FormularioBase(ConPermiso, SuccessMessageMixin):
    """Alta y modificación comparten el mismo template (taller/form.html)."""
    template_name = "taller/form.html"
    titulo = ""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = self.titulo
        ctx["volver"] = self.success_url
        return ctx


class AuditadoMixin:
    """Deja asentada en la auditoría cada alta o modificación hecha con las clases base.
    Cada vista puede cambiar la acción o el detalle (CompraCreate usa "NUEVA_COMPRA")."""
    accion_auditoria = ""

    def detalle_auditoria(self):
        return f"{self.model._meta.verbose_name.capitalize()}: {self.object}"

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        auditar(self.request, self.accion_auditoria, self.detalle_auditoria())
        return respuesta


class AltaBase(AuditadoMixin, FormularioBase, CreateView):
    accion = "add"
    accion_auditoria = "ALTA"


class ModificacionBase(AuditadoMixin, FormularioBase, UpdateView):
    accion = "change"
    accion_auditoria = "MODIFICACION"


class BajaBase(ConPermiso, FormView):
    """Baja LÓGICA: no borra la fila, la marca como inactiva con usuario, fecha y motivo.
    Deja de aparecer en listados y para elegir en ventas o compras nuevas, pero sigue en la
    base y en el historial. Se puede reactivar. Usa el permiso "delete_<modelo>"."""
    accion = "delete"
    form_class = BajaForm
    template_name = "taller/baja.html"
    success_url = None

    def dispatch(self, request, *args, **kwargs):
        self.object = get_object_or_404(self.model, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def impedimento(self):
        """Devuelve un texto si no se puede dar de baja; cada hijo puede sumar reglas."""
        return None

    def aviso(self):
        return ""

    def get(self, request, *args, **kwargs):
        if not self.object.activo:
            messages.error(request, f"{self.object} ya estaba dado de baja.")
            return redirect(self.success_url)
        problema = self.impedimento()
        if problema:
            messages.error(request, problema)
            return redirect(self.success_url)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(object=self.object, aviso=self.aviso(), volver=self.success_url,
                   tipo=self.model._meta.verbose_name)
        return ctx

    def form_valid(self, form):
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
    accion = "delete"
    success_url = None

    def post(self, request, pk):
        objeto = get_object_or_404(self.model, pk=pk)
        if not objeto.activo:
            objeto.reactivar()
            auditar(request, "REACTIVACION", f"{self.model._meta.verbose_name.capitalize()}: {objeto}")
            messages.success(request, f"{objeto} reactivado.")
        return redirect(self.success_url)


# ---------- Panel ----------

def deudores():
    """Clientes que deben, de mayor a menor: cuánto, desde cuándo, cuántas entregas sin cubrir
    y si pasaron su límite de crédito."""
    cuentas = {cid: c for cid, c in cc.calcular_cuentas().items() if c.deuda > 0}
    pendientes = {vid: cid for cid, c in cuentas.items() for vid, e in c.ventas.items() if e.saldo > 0}
    fechas = dict(Venta.objects.filter(pk__in=pendientes).values_list("pk", "fecha"))
    clientes = Cliente.objects.in_bulk(cuentas)
    lista = []
    for cid, cuenta in cuentas.items():
        mias = [fechas[vid] for vid, c in pendientes.items() if c == cid]
        cliente = clientes[cid]
        lista.append({"cliente": cliente, "deuda": cuenta.deuda, "desde": min(mias) if mias else None,
                      "entregas": len(mias),
                      "excedido": bool(cliente.limite_credito) and cuenta.deuda > cliente.limite_credito})
    return sorted(lista, key=lambda d: -d["deuda"])


class InicioView(LoginRequiredMixin, TemplateView):
    template_name = "taller/inicio.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        del_mes = vigentes().filter(venta__fecha__year=hoy.year, venta__fecha__month=hoy.month)
        lista = deudores()
        ctx.update(
            # Stock de los productos de los que salen otros (el bidón 5 L).
            stock_bidones=Producto.objects.filter(variantes__isnull=False).distinct()
                                          .aggregate(t=Sum("stock"))["t"] or 0,
            deuda_total=plata(sum(d["deuda"] for d in lista)),
            vendido_mes=plata(del_mes.aggregate(t=Sum(SUBTOTAL))["t"]),
            unidades_mes=del_mes.aggregate(t=Sum("cantidad"))["t"] or 0,
            deudores=lista,
            excedidos=[d for d in lista if d["excedido"]],
            stock_bajo=[p for p in Producto.objects.filter(stock_de__isnull=True, stock_minimo__gt=0) if p.stock_bajo],
            ultimas_ventas=cc.con_estado(Venta.objects.filter(anulada_el__isnull=True).select_related("cliente")
                                         .prefetch_related("items__producto")[:6]),
        )
        return ctx


# ---------- Clientes ----------

class ClienteList(ListadoBase):
    model = Cliente
    campos_busqueda = ["nombre", "telefono", "direccion"]

    def get_queryset(self):
        # Totales por cliente calculados por la base de datos (annotate = una columna extra).
        bidones = (vigentes().filter(venta__cliente=OuterRef("pk")).values("venta__cliente")
                   .annotate(t=Sum("cantidad")).values("t"))
        return cc.anotar_saldos(super().get_queryset()).annotate(
            bidones=Coalesce(Subquery(bidones), 0)).order_by("nombre")  # con annotate hay que repetir el orden


class ClienteDetalle(ConPermiso, DetailView):
    """Cuenta corriente del cliente: todas sus entregas, lo cobrado y lo que debe
    (lo mismo que tenía cada hoja de cliente en el Excel)."""
    model = Cliente
    template_name = "taller/cliente_detalle.html"

    def get_context_data(self, **kwargs):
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
        )
        return ctx


class CreditoMixin:
    """El límite de crédito solo lo ve y lo cambia quien tiene permiso (el Dueño):
    si no, un empleado podría subirle el cupo a un cliente."""

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if not self.request.user.has_perm("taller.gestionar_credito"):
            form.fields.pop("limite_credito", None)
        return form


class ClienteCreate(CreditoMixin, AltaBase):
    model = Cliente
    form_class = ClienteForm
    success_url = reverse_lazy("cliente_list")
    success_message = "Cliente creado."
    titulo = "Nuevo cliente"


class ClienteUpdate(CreditoMixin, ModificacionBase):
    model = Cliente
    form_class = ClienteForm
    success_url = reverse_lazy("cliente_list")
    success_message = "Cliente actualizado."
    titulo = "Editar cliente"


class ClienteBaja(BajaBase):
    model = Cliente
    success_url = reverse_lazy("cliente_list")

    def aviso(self):
        deuda = cc.cuenta_de(self.object).deuda
        if deuda:
            return (f"Este cliente debe {pesos(deuda)}. La deuda sigue registrada y se ve en el panel; "
                    f"solo deja de aparecer para ventas nuevas.")
        return ""


class ClienteReactivar(ReactivarBase):
    model = Cliente
    success_url = reverse_lazy("cliente_list")


# ---------- Proveedores ----------

class ProveedorList(ListadoBase):
    model = Proveedor
    campos_busqueda = ["nombre", "telefono"]

    def get_queryset(self):
        vigente = Q(compras__anulada_el__isnull=True)  # las compras anuladas no suman
        return super().get_queryset().annotate(total_comprado=Sum("compras__total", filter=vigente),
                                               cant_compras=Count("compras", filter=vigente)).order_by("nombre")


class ProveedorCreate(AltaBase):
    model = Proveedor
    form_class = ProveedorForm
    success_url = reverse_lazy("proveedor_list")
    success_message = "Proveedor creado."
    titulo = "Nuevo proveedor"


class ProveedorUpdate(ModificacionBase):
    model = Proveedor
    form_class = ProveedorForm
    success_url = reverse_lazy("proveedor_list")
    success_message = "Proveedor actualizado."
    titulo = "Editar proveedor"


class ProveedorBaja(BajaBase):
    model = Proveedor
    success_url = reverse_lazy("proveedor_list")


class ProveedorReactivar(ReactivarBase):
    model = Proveedor
    success_url = reverse_lazy("proveedor_list")


# ---------- Productos ----------

class ProductoList(ListadoBase):
    model = Producto
    campos_busqueda = ["nombre", "codigo"]

    def get_queryset(self):
        return super().get_queryset().select_related("stock_de")


class ProductoCreate(AltaBase):
    model = Producto
    form_class = ProductoForm
    success_url = reverse_lazy("producto_list")
    success_message = "Producto creado."
    titulo = "Nuevo producto"

    def form_valid(self, form):
        # El stock inicial no se guarda directo: entra como movimiento "Stock inicial".
        inicial = form.instance.stock
        form.instance.stock = 0
        with transaction.atomic():
            respuesta = super().form_valid(form)
            self.object.mover_stock(inicial, MovimientoStock.INICIAL, usuario=self.request.user,
                                    detalle="Stock inicial al dar de alta el producto")
        return respuesta


class ProductoUpdate(ModificacionBase):
    model = Producto
    form_class = ProductoForm
    success_url = reverse_lazy("producto_list")
    success_message = "Producto actualizado."
    titulo = "Editar producto"

    def form_valid(self, form):
        # Si el dueño cambió el stock a mano (por un conteo, una rotura), se registra como
        # "Ajuste manual" por la diferencia, en vez de pisar el número sin dejar rastro.
        nuevo = form.instance.stock
        actual = Producto.objects.get(pk=self.object.pk).stock
        form.instance.stock = actual
        try:
            with transaction.atomic():
                respuesta = super().form_valid(form)
                self.object.mover_stock(nuevo - actual, MovimientoStock.AJUSTE, usuario=self.request.user,
                                        detalle=f"Ajuste manual: de {actual} a {nuevo}")
                if nuevo != actual:
                    auditar(self.request, "AJUSTE_STOCK", f"{self.object.nombre}: de {actual} a {nuevo}")
        except StockInsuficiente as e:  # alguien vendió mientras se editaba
            form.add_error("stock", str(e))
            return self.form_invalid(form)
        return respuesta


class ProductoMovimientos(ConPermiso, ListView):
    """Historial de stock de un producto: cada compra, venta, anulación y ajuste."""
    model = MovimientoStock
    template_name = "taller/movimientos.html"
    paginate_by = 25

    def get_queryset(self):
        self.producto = get_object_or_404(Producto.objects.select_related("stock_de"), pk=self.kwargs["pk"])
        return (MovimientoStock.objects.filter(producto=self.producto.producto_stock)
                .select_related("usuario", "venta__cliente", "compra__proveedor"))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["producto"] = self.producto.producto_stock
        ctx["variantes"] = self.producto.producto_stock.variantes.all()
        return ctx


class ProductoBaja(BajaBase):
    model = Producto
    success_url = reverse_lazy("producto_list")

    def impedimento(self):
        activas = self.object.variantes.filter(activo=True)
        if activas.exists():
            nombres = " y ".join(v.nombre for v in activas)
            return f"No se puede dar de baja {self.object}: primero dá de baja {nombres}, que usan su stock."
        return None

    def aviso(self):
        if self.object.stock_de is None and self.object.stock:
            return f"Todavía tiene {self.object.stock} unidades en stock. Quedan registradas en su historial."
        return ""


class ProductoReactivar(ReactivarBase):
    model = Producto
    success_url = reverse_lazy("producto_list")

    def post(self, request, pk):
        producto = get_object_or_404(Producto, pk=pk)
        if producto.stock_de and not producto.stock_de.activo:
            messages.error(request, f"Primero reactivá {producto.stock_de}, del que toma el stock.")
            return redirect(self.success_url)
        return super().post(request, pk)


# ---------- Compras ----------

class CompraList(ListadoBase):
    model = Compra
    campos_busqueda = ["proveedor__nombre", "producto__nombre"]

    def get_queryset(self):
        qs = super().get_queryset().select_related("proveedor", "producto")
        if self.request.GET.get("estado") == "anuladas":
            return qs.filter(anulada_el__isnull=False)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["estado"] = self.request.GET.get("estado", "")
        return ctx


class CompraCreate(AltaBase):
    model = Compra
    form_class = CompraForm
    success_url = reverse_lazy("compra_list")
    success_message = "Compra registrada. Se sumó al stock."
    titulo = "Nueva compra"
    accion_auditoria = "NUEVA_COMPRA"

    def detalle_auditoria(self):
        c = self.object
        return f"Compra #{c.pk} a {c.proveedor}: {c.cantidad} {c.producto.nombre} por {pesos(c.total)}"

    def form_valid(self, form):
        # transaction.atomic: o se guarda todo (compra + stock) o nada.
        with transaction.atomic():
            respuesta = super().form_valid(form)
            c = self.object
            c.producto.mover_stock(c.cantidad, MovimientoStock.COMPRA, usuario=self.request.user, compra=c,
                                   detalle=f"Compra a {c.proveedor}: {c.cantidad} u. por {pesos(c.total)}")
        return respuesta


class CompraUpdate(ModificacionBase):
    model = Compra
    form_class = CompraForm
    success_url = reverse_lazy("compra_list")
    success_message = "Compra actualizada. Se ajustó el stock."
    titulo = "Editar compra"
    accion_auditoria = "EDITAR_COMPRA"

    def detalle_auditoria(self):
        c = self.object
        return f"Compra #{c.pk} a {c.proveedor}: ahora {c.cantidad} {c.producto.nombre} por {pesos(c.total)}"

    def get_queryset(self):
        return Compra.objects.filter(anulada_el__isnull=True)  # una compra anulada no se edita

    def form_valid(self, form):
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
    template_name = "taller/anular_compra.html"

    def dispatch(self, request, *args, **kwargs):
        self.compra = get_object_or_404(Compra.objects.select_related("producto", "proveedor"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        if self.compra.anulada:
            messages.error(request, "Esa compra ya estaba anulada.")
            return redirect("compra_list")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["compra"] = self.compra
        return ctx

    def form_valid(self, form):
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


# ---------- Ventas ----------

class VentaList(ListadoBase):
    model = Venta
    campos_busqueda = ["cliente__nombre", "items__producto__nombre"]

    def get_queryset(self):
        qs = (super().get_queryset().select_related("cliente", "vendedor")
              .prefetch_related("items__producto"))
        estado = self.request.GET.get("estado")
        if estado == "deuda":  # el estado de pago se calcula, no está en la tabla
            qs = qs.filter(pk__in=cc.ids_por_estado(cc.PENDIENTE, cc.PARCIAL))
        elif estado == "pagadas":
            qs = qs.filter(pk__in=cc.ids_por_estado(cc.PAGADA))
        elif estado == "anuladas":
            qs = qs.filter(anulada_el__isnull=False)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["estado"] = self.request.GET.get("estado", "")
        ctx["object_list"] = cc.con_estado(ctx["object_list"])  # solo las de esta página
        ctx["puede_cobrar"] = self.request.user.has_perm("taller.add_pago")
        return ctx


class VentaCreate(ConPermiso, FormView):
    """Una venta tiene varios renglones (VentaItem). Para eso usamos un formset:
    el formulario de la venta + N formularios de renglones, validados juntos."""
    model = Venta
    accion = "add"
    form_class = VentaForm
    template_name = "taller/venta_form.html"

    def get_initial(self):
        inicial = super().get_initial()
        if "cliente" in self.request.GET:  # viene desde la cuenta del cliente
            inicial["cliente"] = self.request.GET["cliente"]
        return inicial

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if not self.request.user.has_perm("taller.gestionar_credito"):
            form.fields.pop("autorizar_exceso")
        return form

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = kwargs.get("items") or VentaItemFormSet()
        return ctx

    def control_credito(self, form, items):
        """Si la venta queda fiada y con ella el cliente pasa su límite de crédito, se frena.
        Quien tiene permiso (el Dueño) puede autorizarla tildando la casilla; queda auditado."""
        d = form.cleaned_data
        cliente, limite = d["cliente"], d["cliente"].limite_credito
        if d["cobrada"] or not limite:
            return True
        total = sum((f.cleaned_data["cantidad"] * (f.cleaned_data.get("precio_unitario")
                                                   or f.cleaned_data["producto"].precio_venta)
                     for f in items if f.cleaned_data and f.cleaned_data.get("producto")), Decimal("0"))
        deuda_nueva = cc.cuenta_de(cliente).saldo + total
        if deuda_nueva <= limite:
            return True
        texto = (f"Con esta venta {cliente} debería {pesos(deuda_nueva)} y su límite de crédito es "
                 f"{pesos(limite)}.")
        if d.get("autorizar_exceso"):
            self.exceso = texto
            return True
        if "autorizar_exceso" in form.fields:
            texto += " Si querés venderle igual, tildá \"Autorizar aunque supere el límite\"."
        else:
            texto += " Cobrale en el momento o pedile al dueño que la autorice."
        form.add_error(None, texto)
        return False

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        items = VentaItemFormSet(request.POST)
        self.exceso = None
        if not (form.is_valid() and items.is_valid() and self.control_credito(form, items)):
            return self.render_to_response(self.get_context_data(form=form, items=items))

        d = form.cleaned_data
        fecha = (timezone.now() if d["fecha"] == timezone.localdate()
                 else timezone.make_aware(datetime.combine(d["fecha"], time(12))))
        try:
            with transaction.atomic():
                venta = Venta.objects.create(cliente=d["cliente"], fecha=fecha, vendedor=request.user)
                for item_form in items:
                    if item_form.cleaned_data and item_form.cleaned_data.get("producto"):
                        item = item_form.save(commit=False)
                        item.venta = venta
                        if item.precio_unitario is None:
                            item.precio_unitario = item.producto.precio_venta  # precio de lista
                        item.save()
                        item.producto.mover_stock(
                            -item.cantidad, MovimientoStock.VENTA, usuario=request.user, venta=venta,
                            detalle=f"Venta #{venta.pk} a {venta.cliente}: {item.cantidad} {item.producto.nombre}")
                if d["cobrada"]:  # cobrada en el momento = un pago por el total, aplicado a esta venta
                    Pago.objects.create(cliente=venta.cliente, fecha=d["fecha"], monto=venta.total, medio=d["medio"],
                                        venta=venta, registrado_por=request.user)
                auditar(request, "NUEVA_VENTA", f"Venta #{venta.pk} a {venta.cliente} por {pesos(venta.total)}"
                                                + (" (cobrada)" if d["cobrada"] else " (fiada)"))
                if self.exceso:
                    auditar(request, "LIMITE_SUPERADO", f"Venta #{venta.pk}: {self.exceso}")
        except StockInsuficiente as e:
            # Otro usuario vendió esos bidones entre que se abrió el formulario y se guardó:
            # la transacción se deshace entera (no queda una venta a medias).
            form.add_error(None, str(e))
            return self.render_to_response(self.get_context_data(form=form, items=items))

        estado = cc.con_estado([venta])[0].estado_texto.lower()
        messages.success(request, f"Venta #{venta.pk} registrada ({estado}) por {pesos(venta.total)}.")
        return redirect("venta_remito", pk=venta.pk)


class VentaRemito(ConPermiso, DetailView):
    model = Venta
    template_name = "taller/remito.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.items.select_related("producto")
        ctx["fecha_local"] = timezone.localtime(self.object.fecha)
        ctx["object"] = cc.con_estado([self.object])[0]
        ctx["puede_cobrar"] = self.request.user.has_perm("taller.add_pago")
        return ctx


class VentaCobrar(ConPermiso, View):
    """El botón "Cobrar" de una venta abre el formulario de pago ya completado con el saldo
    de esa venta (se puede cambiar el monto para un pago parcial)."""
    model = Pago
    accion = "add"

    def get(self, request, pk):
        venta = cc.con_estado([get_object_or_404(Venta, pk=pk)])[0]
        if venta.anulada or venta.saldo <= 0:
            messages.error(request, "Esa venta está anulada." if venta.anulada else "Esa venta ya está paga.")
            return redirect(volver_seguro(request, reverse("venta_list")))
        destino = f"{reverse('pago_create')}?cliente={venta.cliente_id}&venta={venta.pk}&monto={venta.saldo}"
        if request.GET.get("volver"):
            destino += f"&volver={request.GET['volver']}"
        return redirect(destino)


class VentaAnular(ConPermiso, FormView):
    """Anular una venta NO la borra: queda marcada con quién, cuándo y por qué, el stock
    vuelve (con su movimiento) y deja de contar en deudas y reportes.
    Usa el permiso "delete_venta": el empleado no puede anular."""
    model = Venta
    accion = "delete"
    form_class = AnulacionForm
    template_name = "taller/anular.html"

    def dispatch(self, request, *args, **kwargs):
        self.venta = get_object_or_404(Venta, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        if self.venta.anulada:
            messages.error(request, "Esa venta ya estaba anulada.")
            return redirect("venta_list")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["venta"] = cc.con_estado([self.venta])[0]
        return ctx

    def form_valid(self, form):
        with transaction.atomic():
            # UPDATE condicionado: si dos personas anulan a la vez, solo una devuelve el stock.
            marcadas = Venta.objects.filter(pk=self.venta.pk, anulada_el__isnull=True).update(
                anulada_el=timezone.now(), anulada_por=self.request.user,
                motivo_anulacion=form.cleaned_data["motivo"])
            if marcadas:
                self.venta.devolver_stock(usuario=self.request.user)
        if marcadas:
            auditar(self.request, "ANULAR_VENTA", f"Venta #{self.venta.pk} de {self.venta.cliente}: "
                                                  f"{form.cleaned_data['motivo']}")
            messages.success(self.request, f"Venta #{self.venta.pk} anulada. Los bidones volvieron al stock.")
        else:
            messages.error(self.request, "Esa venta ya estaba anulada.")
        return redirect("venta_list")


# ---------- Pagos ----------

class PagoList(ListadoBase):
    model = Pago
    campos_busqueda = ["cliente__nombre", "observacion"]

    def get_queryset(self):
        qs = super().get_queryset().select_related("cliente", "venta", "registrado_por")
        if self.request.GET.get("estado") == "anuladas":
            return qs.filter(anulada_el__isnull=False)
        return qs

    def get_context_data(self, **kwargs):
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
        inicial = super().get_initial()
        for campo in ("cliente", "venta", "monto"):
            if self.request.GET.get(campo):
                inicial[campo] = self.request.GET[campo]
        return inicial

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        venta_id = self.request.GET.get("venta") or self.request.POST.get("venta")
        if venta_id and str(venta_id).isdigit():
            ctx["nota"] = f"Se aplica primero a la venta #{venta_id}. Si sobra, cubre otras deudas o queda a favor."
        ctx["volver"] = volver_seguro(self.request, reverse("pago_list"))
        return ctx

    def get_success_url(self):
        return volver_seguro(self.request, reverse("cliente_detalle", args=[self.object.cliente_id]))

    def detalle_auditoria(self):
        p = self.object
        destino = f" (venta #{p.venta_id})" if p.venta_id else ""
        return f"Pago de {p.cliente} por {pesos(p.monto)} en {p.get_medio_display().lower()}{destino}"

    def form_valid(self, form):
        form.instance.registrado_por = self.request.user
        return super().form_valid(form)

    def get_success_message(self, cleaned_data):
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
    template_name = "taller/anular_pago.html"

    def dispatch(self, request, *args, **kwargs):
        self.pago = get_object_or_404(Pago.objects.select_related("cliente"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        if self.pago.anulada:
            messages.error(request, "Ese pago ya estaba anulado.")
            return redirect("pago_list")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["pago"] = self.pago
        return ctx

    def form_valid(self, form):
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


# ---------- Reportes ----------

def pagos_vigentes():
    return Pago.objects.filter(anulada_el__isnull=True)


def totales_mes(anio, mes):
    """Lo entregado (por fecha de entrega), lo cobrado (por fecha de pago) y lo comprado en un mes."""
    vendido = vigentes().filter(venta__fecha__year=anio, venta__fecha__month=mes)
    return {
        "vendido": plata(vendido.aggregate(t=Sum(SUBTOTAL))["t"]),
        "unidades": vendido.aggregate(t=Sum("cantidad"))["t"] or 0,
        "cobrado": plata(pagos_vigentes().filter(fecha__year=anio, fecha__month=mes).aggregate(t=Sum("monto"))["t"]),
        "comprado": plata(Compra.objects.filter(fecha__year=anio, fecha__month=mes, anulada_el__isnull=True)
                          .aggregate(t=Sum("total"))["t"]),
    }


class ReportesView(AccesoMixin, TemplateView):
    template_name = "taller/reportes.html"
    permission_required = "taller.ver_reportes"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        # ?mes=2026-08  (si no viene, el mes actual)
        try:
            anio, mes = map(int, self.request.GET.get("mes", "").split("-"))
            date(anio, mes, 1)
        except ValueError:
            anio, mes = hoy.year, hoy.month

        del_mes = vigentes().filter(venta__fecha__year=anio, venta__fecha__month=mes)

        # Totales históricos (todo el período), como la hoja INGRESO del Excel.
        todo = vigentes()
        entregado = plata(todo.aggregate(t=Sum(SUBTOTAL))["t"])
        cobrado = plata(pagos_vigentes().aggregate(t=Sum("monto"))["t"])
        cuentas = cc.calcular_cuentas().values()
        deuda = plata(sum((c.deuda for c in cuentas), Decimal("0")))
        a_favor = plata(sum((c.a_favor for c in cuentas), Decimal("0")))
        comprado = plata(Compra.objects.filter(anulada_el__isnull=True).aggregate(t=Sum("total"))["t"])

        # Últimos 12 meses (desde el primer movimiento): vendido vs comprado, para el gráfico.
        historico, a, m = [], anio, mes
        for _ in range(12):
            t = totales_mes(a, m)
            historico.append({"etiqueta": f"{m:02d}/{str(a)[2:]}", **t})
            a, m = (a, m - 1) if m > 1 else (a - 1, 12)
        historico.reverse()
        while len(historico) > 1 and not (historico[0]["vendido"] or historico[0]["comprado"]):
            historico.pop(0)  # saca los meses vacíos anteriores al primer movimiento
        tope = max([max(h["vendido"], h["comprado"]) for h in historico] + [Decimal("1")])
        for h in historico:
            h["pct_vendido"] = round(h["vendido"] / tope * 100)
            h["pct_comprado"] = round(h["comprado"] / tope * 100)

        ctx.update(
            mes_valor=f"{anio}-{mes:02d}", mes=totales_mes(anio, mes),
            por_producto=del_mes.values("producto__nombre").annotate(cant=Sum("cantidad"), total=Sum(SUBTOTAL)).order_by("-cant"),
            por_cliente=del_mes.values("venta__cliente__nombre").annotate(cant=Sum("cantidad"), total=Sum(SUBTOTAL)).order_by("-cant"),
            entregado=entregado, cobrado=cobrado, deuda=deuda, a_favor=a_favor, comprado=comprado,
            caja=cobrado - comprado, historico=historico,
        )
        return ctx


# ---------- Auditoría ----------

class AuditoriaList(ListadoBase):
    """Quién hizo qué y cuándo. Solo lectura, para el Dueño (permiso view_auditoria)."""
    model = Auditoria
    paginate_by = 30
    campos_busqueda = ["detalle", "usuario__username", "ip"]

    def get_queryset(self):
        qs = super().get_queryset().select_related("usuario")
        if self.request.GET.get("accion") in ACCIONES:
            qs = qs.filter(accion=self.request.GET["accion"])
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["acciones"] = ACCIONES
        ctx["accion"] = self.request.GET.get("accion", "")
        for registro in ctx["object_list"]:
            registro.accion_texto = ACCIONES.get(registro.accion, registro.accion)
        return ctx


# ---------- Usuarios ----------
# El ADMINISTRADOR (superusuario) se crea SOLO desde la base: `python manage.py createsuperuser`.
# Desde acá el administrador crea y gestiona los usuarios comunes (Dueño / Empleado).
# Los usuarios no se borran: se desactivan (no pueden entrar, pero su historial queda).

class SoloAdministrador(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_superuser

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return redirect_to_login(self.request.get_full_path())
        raise PermissionDenied


def usuarios_comunes():
    """Los administradores no se tocan desde la app (ni se editan, ni se desactivan)."""
    return User.objects.filter(is_superuser=False)


class UsuarioList(SoloAdministrador, ListView):
    model = User
    template_name = "taller/usuario_list.html"
    paginate_by = 15

    def get_queryset(self):
        qs = User.objects.prefetch_related("groups").order_by("-is_superuser", "username")
        qs = qs.filter(is_active=self.request.GET.get("bajas") != "1")
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(q=self.request.GET.get("q", ""), ver_bajas=self.request.GET.get("bajas") == "1",
                   con_bajas=True, puede_crear=True)
        return ctx


class UsuarioFormBase(SoloAdministrador, SuccessMessageMixin):
    template_name = "taller/form.html"
    success_url = reverse_lazy("usuario_list")
    titulo = ""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(titulo=self.titulo, volver=self.success_url)
        return ctx


class UsuarioCreate(UsuarioFormBase, CreateView):
    form_class = UsuarioCrearForm
    titulo = "Nuevo usuario"
    success_message = "Usuario %(username)s creado."

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        auditar(self.request, "USUARIO_ALTA", f"{self.object.username} con rol {form.cleaned_data['rol']}")
        return respuesta


class UsuarioUpdate(UsuarioFormBase, UpdateView):
    form_class = UsuarioEditarForm
    success_message = "Usuario actualizado."

    def get_queryset(self):
        return usuarios_comunes()

    @property
    def titulo(self):
        return f"Editar usuario {self.object.username}"

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        auditar(self.request, "USUARIO_MODIFICACION", f"{self.object.username}: rol {form.cleaned_data['rol']}")
        return respuesta


class UsuarioClave(UsuarioFormBase, FormView):
    form_class = UsuarioClaveForm
    success_message = "Contraseña cambiada."

    def dispatch(self, request, *args, **kwargs):
        self.usuario = get_object_or_404(usuarios_comunes(), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    @property
    def titulo(self):
        return f"Nueva contraseña para {self.usuario.username}"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.usuario
        return kwargs

    def form_valid(self, form):
        form.save()
        auditar(self.request, "USUARIO_CLAVE", f"Contraseña de {self.usuario.username}")
        return super().form_valid(form)


class UsuarioBaja(SoloAdministrador, FormView):
    form_class = BajaForm
    template_name = "taller/baja.html"
    success_url = reverse_lazy("usuario_list")

    def dispatch(self, request, *args, **kwargs):
        self.object = get_object_or_404(usuarios_comunes(), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(object=self.object, volver=self.success_url, tipo="usuario",
                   aviso="No va a poder iniciar sesión. Todo lo que registró queda en el historial.")
        return ctx

    def form_valid(self, form):
        if self.object.is_active:
            User.objects.filter(pk=self.object.pk).update(is_active=False)
            auditar(self.request, "USUARIO_BAJA", f"{self.object.username}: {form.cleaned_data['motivo']}")
            messages.success(self.request, f"Usuario {self.object.username} desactivado.")
        return redirect(self.success_url)


class UsuarioReactivar(SoloAdministrador, View):
    def post(self, request, pk):
        usuario = get_object_or_404(usuarios_comunes(), pk=pk)
        if not usuario.is_active:
            User.objects.filter(pk=usuario.pk).update(is_active=True)
            auditar(request, "USUARIO_REACTIVACION", usuario.username)
            messages.success(request, f"Usuario {usuario.username} reactivado.")
        return redirect("usuario_list")
