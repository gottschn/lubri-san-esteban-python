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

from .forms import (AnulacionForm, BajaForm, ClienteForm, CobroForm, CompraForm, ProductoForm, ProveedorForm,
                    VentaForm, VentaItemFormSet)
from .models import (Cliente, Compra, MovimientoStock, Producto, Proveedor, StockInsuficiente, Venta,
                     VentaItem)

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


class AltaBase(FormularioBase, CreateView):
    accion = "add"


class ModificacionBase(FormularioBase, UpdateView):
    accion = "change"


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
            messages.success(self.request, f"{self.object} dado de baja. Podés reactivarlo desde \"Ver dados de baja\".")
        return redirect(self.success_url)


class ReactivarBase(ConPermiso, View):
    accion = "delete"
    success_url = None

    def post(self, request, pk):
        objeto = get_object_or_404(self.model, pk=pk)
        if not objeto.activo:
            objeto.reactivar()
            messages.success(request, f"{objeto} reactivado.")
        return redirect(self.success_url)


# ---------- Panel ----------

def deuda_por_cliente():
    """Ventas sin cobrar agrupadas por cliente: cuánto debe y desde cuándo."""
    return (vigentes().filter(venta__fecha_pago__isnull=True)
            .values("venta__cliente__pk", "venta__cliente__nombre", "venta__cliente__telefono")
            .annotate(deuda=Sum(SUBTOTAL), desde=Min("venta__fecha"),
                      entregas=Count("venta", distinct=True))
            .order_by("-deuda"))


class InicioView(LoginRequiredMixin, TemplateView):
    template_name = "taller/inicio.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        del_mes = vigentes().filter(venta__fecha__year=hoy.year, venta__fecha__month=hoy.month)
        deudores = list(deuda_por_cliente())
        ctx.update(
            # Stock de los productos de los que salen otros (el bidón 5 L).
            stock_bidones=Producto.objects.filter(variantes__isnull=False).distinct()
                                          .aggregate(t=Sum("stock"))["t"] or 0,
            deuda_total=plata(sum(d["deuda"] for d in deudores)),
            vendido_mes=plata(del_mes.aggregate(t=Sum(SUBTOTAL))["t"]),
            unidades_mes=del_mes.aggregate(t=Sum("cantidad"))["t"] or 0,
            deudores=deudores,
            stock_bajo=[p for p in Producto.objects.filter(stock_de__isnull=True, stock_minimo__gt=0) if p.stock_bajo],
            ultimas_ventas=Venta.objects.filter(anulada_el__isnull=True).select_related("cliente")
                                        .prefetch_related("items__producto")[:6],
        )
        return ctx


# ---------- Clientes ----------

class ClienteList(ListadoBase):
    model = Cliente
    campos_busqueda = ["nombre", "telefono", "direccion"]

    def get_queryset(self):
        # Totales por cliente calculados por la base de datos (annotate = una columna extra).
        vigente = Q(ventas__anulada_el__isnull=True)  # las ventas anuladas no suman
        subtotal = ExpressionWrapper(F("ventas__items__cantidad") * F("ventas__items__precio_unitario"),
                                     output_field=DecimalField(max_digits=14, decimal_places=2))
        return super().get_queryset().annotate(
            bidones=Sum("ventas__items__cantidad", filter=vigente),
            entregado=Sum(subtotal, filter=vigente),
            deuda=Sum(subtotal, filter=vigente & Q(ventas__fecha_pago__isnull=True)),
        ).order_by("nombre")  # con annotate hay que repetir el orden


class ClienteDetalle(ConPermiso, DetailView):
    """Cuenta corriente del cliente: todas sus entregas, lo cobrado y lo que debe
    (lo mismo que tenía cada hoja de cliente en el Excel)."""
    model = Cliente
    template_name = "taller/cliente_detalle.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        items = vigentes().filter(venta__cliente=self.object)
        entregado = plata(items.aggregate(t=Sum(SUBTOTAL))["t"])
        deuda = plata(items.filter(venta__fecha_pago__isnull=True).aggregate(t=Sum(SUBTOTAL))["t"])
        ctx.update(
            ventas=self.object.ventas.prefetch_related("items__producto"),
            entregado=entregado, cobrado=entregado - deuda, deuda=deuda,
            por_producto=items.values("producto__nombre").annotate(cant=Sum("cantidad")).order_by("-cant"),
            puede_cobrar=self.request.user.has_perm("taller.change_venta"),
        )
        return ctx


class ClienteCreate(AltaBase):
    model = Cliente
    form_class = ClienteForm
    success_url = reverse_lazy("cliente_list")
    success_message = "Cliente creado."
    titulo = "Nuevo cliente"


class ClienteUpdate(ModificacionBase):
    model = Cliente
    form_class = ClienteForm
    success_url = reverse_lazy("cliente_list")
    success_message = "Cliente actualizado."
    titulo = "Editar cliente"


class ClienteBaja(BajaBase):
    model = Cliente
    success_url = reverse_lazy("cliente_list")

    def aviso(self):
        deuda = vigentes().filter(venta__cliente=self.object, venta__fecha_pago__isnull=True).aggregate(t=Sum(SUBTOTAL))["t"]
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
        if estado == "deuda":
            qs = qs.filter(fecha_pago__isnull=True, anulada_el__isnull=True)
        elif estado == "pagadas":
            qs = qs.filter(fecha_pago__isnull=False, anulada_el__isnull=True)
        elif estado == "anuladas":
            qs = qs.filter(anulada_el__isnull=False)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["estado"] = self.request.GET.get("estado", "")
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

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = kwargs.get("items") or VentaItemFormSet()
        return ctx

    def post(self, request, *args, **kwargs):
        form = self.get_form()
        items = VentaItemFormSet(request.POST)
        if not (form.is_valid() and items.is_valid()):
            return self.render_to_response(self.get_context_data(form=form, items=items))

        d = form.cleaned_data
        fecha = (timezone.now() if d["fecha"] == timezone.localdate()
                 else timezone.make_aware(datetime.combine(d["fecha"], time(12))))
        try:
            with transaction.atomic():
                venta = Venta.objects.create(cliente=d["cliente"], fecha=fecha, vendedor=request.user,
                                             fecha_pago=d["fecha"] if d["cobrada"] else None)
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
        except StockInsuficiente as e:
            # Otro usuario vendió esos bidones entre que se abrió el formulario y se guardó:
            # la transacción se deshace entera (no queda una venta a medias).
            form.add_error(None, str(e))
            return self.render_to_response(self.get_context_data(form=form, items=items))

        estado = "cobrada" if venta.pagada else "en deuda"
        messages.success(request, f"Venta #{venta.pk} registrada ({estado}) por {pesos(venta.total)}.")
        return redirect("venta_remito", pk=venta.pk)


class VentaRemito(ConPermiso, DetailView):
    model = Venta
    template_name = "taller/remito.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.items.select_related("producto")
        ctx["fecha_local"] = timezone.localtime(self.object.fecha)
        return ctx


class VentaCobrar(ConPermiso, FormView):
    """Registra el cobro de una venta que estaba en deuda."""
    model = Venta
    accion = "change"
    form_class = CobroForm
    template_name = "taller/cobrar.html"

    def dispatch(self, request, *args, **kwargs):
        self.venta = get_object_or_404(Venta, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        if self.venta.anulada:
            messages.error(request, "Esa venta está anulada: no se puede cobrar.")
            return redirect(self.url_volver())
        if self.venta.pagada:
            messages.error(request, "Esa venta ya estaba cobrada.")
            return redirect(self.url_volver())
        return super().get(request, *args, **kwargs)

    def url_volver(self):
        """A dónde volver después de cobrar. Solo se aceptan direcciones de este mismo sitio:
        si no, alguien podría armar un link que, tras cobrar, lleve a una página falsa."""
        url = self.request.POST.get("volver") or self.request.GET.get("volver")
        if url and url_has_allowed_host_and_scheme(url, allowed_hosts={self.request.get_host()},
                                                   require_https=self.request.is_secure()):
            return url
        return reverse("venta_list")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["venta"] = self.venta  # el formulario valida que no sea anterior a la entrega
        return kwargs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["venta"] = self.venta
        ctx["volver"] = self.url_volver()
        return ctx

    def form_valid(self, form):
        # UPDATE condicionado a "todavía sin cobrar": si dos personas cobran a la vez,
        # solo la primera lo registra.
        cobradas = Venta.objects.filter(pk=self.venta.pk, fecha_pago__isnull=True, anulada_el__isnull=True).update(
            fecha_pago=form.cleaned_data["fecha_pago"])
        if cobradas:
            messages.success(self.request, f"Cobro registrado: {pesos(self.venta.total)} de {self.venta.cliente}.")
        else:
            messages.error(self.request, "Esa venta ya estaba cobrada o anulada.")
        return redirect(self.url_volver())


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
        ctx["venta"] = self.venta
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
            messages.success(self.request, f"Venta #{self.venta.pk} anulada. Los bidones volvieron al stock.")
        else:
            messages.error(self.request, "Esa venta ya estaba anulada.")
        return redirect("venta_list")


# ---------- Reportes ----------

def totales_mes(anio, mes):
    """Lo entregado (por fecha de entrega), lo cobrado (por fecha de pago) y lo comprado en un mes."""
    vendido = vigentes().filter(venta__fecha__year=anio, venta__fecha__month=mes)
    return {
        "vendido": plata(vendido.aggregate(t=Sum(SUBTOTAL))["t"]),
        "unidades": vendido.aggregate(t=Sum("cantidad"))["t"] or 0,
        "cobrado": plata(vigentes().filter(venta__fecha_pago__year=anio, venta__fecha_pago__month=mes)
                         .aggregate(t=Sum(SUBTOTAL))["t"]),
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
        deuda = plata(todo.filter(venta__fecha_pago__isnull=True).aggregate(t=Sum(SUBTOTAL))["t"])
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
            entregado=entregado, cobrado=entregado - deuda, deuda=deuda, comprado=comprado,
            caja=entregado - deuda - comprado, historico=historico,
        )
        return ctx
