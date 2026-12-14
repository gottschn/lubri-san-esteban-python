"""Compras a proveedores: suman stock."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from .base import PRECIO_POSITIVO
from .productos import Producto
from .proveedores import Proveedor


class Compra(models.Model):
    """Compra a un proveedor: suma stock. Se guarda el total pagado tal como figura
    en la factura (precio unitario = total / cantidad)."""
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="compras")
    fecha = models.DateField(default=timezone.localdate)
    # Solo se compran productos con stock propio (no el bc/ba, que salen del bidón 5 L).
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="compras",
                                 limit_choices_to={"stock_de__isnull": True})
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    total = models.DecimalField("Total pagado", max_digits=12, decimal_places=2, validators=[PRECIO_POSITIVO])
    # Igual que las ventas: una compra no se borra, se anula (y se descuenta su stock).
    anulada_el = models.DateTimeField("Anulada el", null=True, blank=True, editable=False)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, editable=False, related_name="compras_anuladas")
    motivo_anulacion = models.CharField("Motivo de la anulación", max_length=200, blank=True, editable=False)

    class Meta:
        """Orden: las más nuevas primero."""
        ordering = ["-fecha", "-id"]

    @property
    def anulada(self):
        """True si la compra está anulada."""
        return self.anulada_el is not None

    @property
    def precio_unitario(self):
        """Precio de cada unidad, redondeado a centavos."""
        return (self.total / self.cantidad).quantize(Decimal("0.01"))

    def __str__(self):
        """Fecha, cantidad y producto."""
        return f"{self.fecha:%d/%m/%Y} - {self.cantidad} x {self.producto.nombre}"
