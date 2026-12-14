"""Productos: ABM, ajustes de stock (quedan en el historial) y el historial de movimientos."""

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views.generic import ListView

from ..forms import ProductoForm
from ..models import MovimientoStock, Producto, StockInsuficiente
from ..servicios.auditoria import auditar
from ..servicios.excel import Pesos
from .base import AltaBase, BajaBase, ConPermiso, ListadoBase, ModificacionBase, ReactivarBase


class ProductoList(ListadoBase):
    """Listado de productos."""
    model = Producto
    template_name = "taller/productos/lista.html"
    campos_busqueda = ["nombre", "codigo"]
    columnas_excel = [("Producto", lambda p: p.nombre), ("Código", lambda p: p.codigo), ("Capacidad", lambda p: p.capacidad),
                      ("Precio de venta", lambda p: Pesos(p.precio_venta) if p.precio_venta else None),
                      ("Stock", lambda p: p.stock_disponible), ("Stock mínimo", lambda p: p.stock_minimo),
                      ("Toma el stock de", lambda p: p.stock_de.nombre if p.stock_de else "")]

    def get_queryset(self):
        """Productos con el producto del que toman stock."""
        return super().get_queryset().select_related("stock_de")


class ProductoCreate(AltaBase):
    """Alta de productos."""
    model = Producto
    form_class = ProductoForm
    success_url = reverse_lazy("producto_list")
    success_message = "Producto creado."
    titulo = "Nuevo producto"

    def form_valid(self, form):
        """Guarda el producto y registra su stock inicial en el historial."""
        # El stock inicial no se guarda directo: entra como movimiento "Stock inicial".
        inicial = form.instance.stock
        form.instance.stock = 0
        with transaction.atomic():
            respuesta = super().form_valid(form)
            self.object.mover_stock(inicial, MovimientoStock.INICIAL, usuario=self.request.user,
                                    detalle="Stock inicial al dar de alta el producto")
        return respuesta


class ProductoUpdate(ModificacionBase):
    """Modificación de productos."""
    model = Producto
    form_class = ProductoForm
    success_url = reverse_lazy("producto_list")
    success_message = "Producto actualizado."
    titulo = "Editar producto"

    def form_valid(self, form):
        """Guarda los cambios; si cambió el stock, lo ajusta con su historial."""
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
    template_name = "taller/productos/movimientos.html"
    paginate_by = 25

    def get_queryset(self):
        """Historial de stock del producto."""
        self.producto = get_object_or_404(Producto.objects.select_related("stock_de"), pk=self.kwargs["pk"])
        return (MovimientoStock.objects.filter(producto=self.producto.producto_stock)
                .select_related("usuario", "venta__cliente", "compra__proveedor"))

    def get_context_data(self, **kwargs):
        """Agrega el producto a la pantalla."""
        ctx = super().get_context_data(**kwargs)
        ctx["producto"] = self.producto.producto_stock
        ctx["variantes"] = self.producto.producto_stock.variantes.all()
        return ctx


class ProductoBaja(BajaBase):
    """Baja lógica de productos."""
    model = Producto
    success_url = reverse_lazy("producto_list")

    def impedimento(self):
        """No se puede dar de baja si tiene variantes activas."""
        activas = self.object.variantes.filter(activo=True)
        if activas.exists():
            nombres = " y ".join(v.nombre for v in activas)
            return f"No se puede dar de baja {self.object}: primero dá de baja {nombres}, que usan su stock."
        return None

    def aviso(self):
        """Avisa si todavía tiene stock."""
        if self.object.stock_de is None and self.object.stock:
            return f"Todavía tiene {self.object.stock} unidades en stock. Quedan registradas en su historial."
        return ""


class ProductoReactivar(ReactivarBase):
    """Reactivación de productos."""
    model = Producto
    success_url = reverse_lazy("producto_list")

    def post(self, request, pk):
        """Reactiva el producto si el producto del que depende está activo."""
        producto = get_object_or_404(Producto, pk=pk)
        if producto.stock_de and not producto.stock_de.activo:
            messages.error(request, f"Primero reactivá {producto.stock_de}, del que toma el stock.")
            return redirect(self.success_url)
        return super().post(request, pk)
