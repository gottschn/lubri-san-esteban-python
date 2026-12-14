"""Productos y su stock. El stock SOLO cambia con Producto.mover_stock(), que deja
cada movimiento anotado en MovimientoStock (el historial o "kardex")."""

from django.conf import settings
from django.db import models
from django.db.models import F
from django.utils import timezone

from .base import PRECIO_POSITIVO, BajaLogica, StockInsuficiente


class Producto(BajaLogica):
    """Producto que se compra y vende; puede tomar el stock de otro (bc y ba usan el del Bidón 5 L)."""
    nombre = models.CharField(max_length=80, unique=True)
    codigo = models.CharField("Código", max_length=10, blank=True, help_text="Ej.: bc, ba")
    capacidad = models.CharField(max_length=20, blank=True, help_text="Ej.: 5 L, 250 ml")
    # Si no tiene precio de venta es algo que solo se compra (envase vacío, insumo).
    precio_venta = models.DecimalField("Precio de venta", max_digits=10, decimal_places=2,
                                       null=True, blank=True, validators=[PRECIO_POSITIVO],
                                       help_text="Vacío = no se vende")
    # PositiveIntegerField: además de validar en el formulario, la base de datos tiene
    # una restricción CHECK (stock >= 0). Nunca puede quedar negativo, ni por error.
    stock = models.PositiveIntegerField(default=0)
    stock_minimo = models.PositiveIntegerField("Stock mínimo", default=0,
                                               help_text="Avisa en el panel al llegar a este número (0 = sin aviso)")
    # El bidón color y el bidón de agua no tienen stock propio: descuentan del "Bidón 5 L".
    stock_de = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="variantes", verbose_name="Toma el stock de",
                                 help_text="Para productos que salen del stock de otro (bc y ba del bidón 5 L)")

    class Meta(BajaLogica.Meta):
        """Orden por nombre."""
        abstract = False
        ordering = ["nombre"]

    @property
    def se_vende(self):
        """True si el producto tiene precio de venta."""
        return self.precio_venta is not None

    @property
    def producto_stock(self):
        """El producto que realmente tiene el stock (él mismo o el del que depende)."""
        return self.stock_de or self

    @property
    def stock_disponible(self):
        """Stock real, el propio o el del producto del que depende."""
        return self.producto_stock.stock

    @property
    def stock_bajo(self):
        """True si el stock llegó al mínimo."""
        return self.stock_de is None and self.stock_minimo > 0 and self.stock <= self.stock_minimo

    def mover_stock(self, cantidad, tipo, *, usuario=None, detalle="", venta=None, compra=None, fecha=None):
        """Suma (o resta, si cantidad es negativa) stock en el producto que lo lleva,
        y deja anotado el movimiento en el historial (MovimientoStock).

        F("stock") hace la cuenta en la base de datos: UPDATE ... SET stock = stock + n.
        Para restar, el UPDATE lleva la condición "WHERE stock >= n": si dos ventas llegan
        al mismo tiempo, la base de datos atiende una por vez y la segunda no encuentra
        stock suficiente, en vez de dejarlo negativo. Si no alcanza -> StockInsuficiente.

        Es el ÚNICO lugar del sistema que cambia el stock: así cada cambio queda registrado."""
        destino = self.producto_stock
        if cantidad == 0:
            return
        filas = Producto.objects.filter(pk=destino.pk)
        if cantidad < 0:
            filas = filas.filter(stock__gte=-cantidad)
        if not filas.update(stock=F("stock") + cantidad):
            destino.refresh_from_db(fields=["stock"])
            raise StockInsuficiente(destino, -cantidad)
        destino.refresh_from_db(fields=["stock"])
        MovimientoStock.objects.create(
            producto=destino, cantidad=cantidad, stock_resultante=destino.stock, tipo=tipo,
            usuario=usuario, detalle=detalle, venta=venta, compra=compra, fecha=fecha or timezone.now())

    def __str__(self):
        """Nombre y código del producto."""
        return f"{self.nombre} ({self.codigo})" if self.codigo else self.nombre


class MovimientoStock(models.Model):
    """Historial de stock (en contabilidad se llama "kardex"): cada suma o resta queda
    anotada con su motivo, quién la hizo y cuánto quedó. Nunca se edita ni se borra.
    La suma de todos los movimientos de un producto tiene que dar su stock actual."""
    INICIAL, COMPRA, VENTA, ANULACION = "INICIAL", "COMPRA", "VENTA", "ANULACION"
    EDICION_COMPRA, ANULACION_COMPRA, AJUSTE = "EDICION_COMPRA", "ANULACION_COMPRA", "AJUSTE"
    TIPOS = [
        (INICIAL, "Stock inicial"), (COMPRA, "Compra"), (VENTA, "Venta"),
        (ANULACION, "Anulación de venta"), (EDICION_COMPRA, "Corrección de compra"),
        (ANULACION_COMPRA, "Anulación de compra"), (AJUSTE, "Ajuste manual"),
    ]

    fecha = models.DateTimeField(default=timezone.now)
    # Siempre el producto que lleva el stock (el bidón 5 L, aunque se haya vendido un bc).
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="movimientos")
    tipo = models.CharField(max_length=20, choices=TIPOS)
    cantidad = models.IntegerField(help_text="Positivo suma, negativo resta")
    stock_resultante = models.PositiveIntegerField("Stock después")
    detalle = models.CharField(max_length=200, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    # Enlaces al origen. SET_NULL: si se borra una compra, el movimiento queda con su detalle.
    venta = models.ForeignKey("taller.Venta", on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos")
    compra = models.ForeignKey("taller.Compra", on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos")

    class Meta:
        """Orden: los más nuevos primero."""
        ordering = ["-fecha", "-id"]
        verbose_name = "movimiento de stock"
        verbose_name_plural = "movimientos de stock"

    def __str__(self):
        """Fecha, tipo, cantidad y producto."""
        return f"{self.fecha:%d/%m/%Y} {self.get_tipo_display()} {self.cantidad:+d} {self.producto.nombre}"
