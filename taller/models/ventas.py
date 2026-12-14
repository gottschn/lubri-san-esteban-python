"""Ventas (entregas) y sus renglones: restan stock."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from .base import PRECIO_POSITIVO
from .clientes import Cliente
from .productos import MovimientoStock, Producto


class Venta(models.Model):
    """Entrega de bidones a un cliente. Lo que se cobra se registra aparte, como Pago:
    el estado (pendiente, parcial, pagada) NO se guarda, se calcula (ver cuenta_corriente.py)."""
    fecha = models.DateTimeField("Fecha de entrega", default=timezone.now)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="ventas")
    vendedor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, editable=False)
    # Anular NO borra la venta: queda marcada, con quién, cuándo y por qué.
    anulada_el = models.DateTimeField("Anulada el", null=True, blank=True, editable=False)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, editable=False, related_name="ventas_anuladas")
    motivo_anulacion = models.CharField("Motivo de la anulación", max_length=200, blank=True, editable=False)

    class Meta:
        """Orden: las más nuevas primero."""
        ordering = ["-fecha", "-id"]
        # Permiso propio (además de add/change/delete/view que Django crea solo).
        # "delete_venta" se usa para ANULAR (ya no se borra nada).
        permissions = [("ver_reportes", "Puede ver los reportes")]

    @property
    def anulada(self):
        """True si la venta está anulada."""
        return self.anulada_el is not None

    @property
    def total(self):
        """Suma de los renglones."""
        return sum((item.subtotal for item in self.items.all()), Decimal("0"))

    @property
    def unidades(self):
        """Cantidad total de bidones de la venta."""
        return sum(item.cantidad for item in self.items.all())

    def devolver_stock(self, usuario=None):
        """Devuelve al stock lo vendido (se usa al anular)."""
        # En el orden en que se cargaron: el historial de stock sale siempre igual.
        for item in self.items.select_related("producto__stock_de").order_by("id"):
            item.producto.mover_stock(item.cantidad, MovimientoStock.ANULACION, usuario=usuario, venta=self,
                                      detalle=f"Anulación venta #{self.pk}: {item.cantidad} {item.producto.nombre}")

    def __str__(self):
        """Número, cliente y fecha."""
        return f"Venta #{self.pk} - {self.cliente} - {timezone.localtime(self.fecha):%d/%m/%Y}"


class VentaItem(models.Model):
    """Cada renglón de la venta. Guarda el precio acordado: cada cliente puede tener
    su precio y un aumento posterior no cambia las ventas viejas."""
    venta = models.ForeignKey(Venta, on_delete=models.CASCADE, related_name="items")
    # PROTECT: no deja borrar un producto que ya se vendió (se perdería el historial).
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="vendidos")
    cantidad = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, validators=[PRECIO_POSITIVO])

    @property
    def subtotal(self):
        """Precio por cantidad."""
        return self.precio_unitario * self.cantidad

    def __str__(self):
        """Cantidad y producto."""
        return f"{self.cantidad} x {self.producto.nombre}"
