"""Clientes y sus precios especiales."""

from django.core.validators import MinValueValidator
from django.db import models

from .base import PRECIO_POSITIVO, TELEFONO, BajaLogica
from .productos import Producto


class Cliente(BajaLogica):
    """Cliente del negocio (lubricentro, comercio, particular), con límite de crédito."""
    TIPOS = [("LUBRICENTRO", "Lubricentro"), ("COMERCIO", "Comercio"), ("OTRO", "Otro")]

    nombre = models.CharField(max_length=80, unique=True)
    tipo = models.CharField(max_length=15, choices=TIPOS, default="LUBRICENTRO")
    telefono = models.CharField("Teléfono", max_length=30, blank=True,  # blank=True -> opcional
                                validators=[TELEFONO])
    direccion = models.CharField("Dirección", max_length=120, blank=True)
    email = models.EmailField(blank=True)
    # Cupo de deuda: si una venta fiada lo supera, el sistema la frena (o pide autorización).
    limite_credito = models.DecimalField("Límite de crédito", max_digits=12, decimal_places=2, default=0,
                                         validators=[MinValueValidator(0)],
                                         help_text="Deuda máxima permitida. 0 = sin límite.")

    class Meta(BajaLogica.Meta):
        """Orden por nombre."""
        abstract = False
        ordering = ["nombre"]
        permissions = [("gestionar_credito", "Puede definir límites de crédito y autorizar excesos")]

    def precio_de(self, producto):
        """Precio que se le cobra a este cliente: el especial si tiene, si no el de lista."""
        especial = next((p.precio for p in self.precios.all() if p.producto_id == producto.pk), None)
        return especial or producto.precio_venta

    def __str__(self):
        """Nombre del cliente."""
        # Así se muestra el cliente en listas desplegables, admin, etc.
        return self.nombre


class PrecioCliente(models.Model):
    """Precio especial de un producto para un cliente (en el Excel, Mema pagaba $ 1.500 el bidón).
    Es configuración: se edita, nunca se borra. Precio vacío = vuelve al precio de lista.
    Las ventas viejas no cambian: cada renglón guarda el precio con el que se vendió."""
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="precios")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="+")
    precio = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[PRECIO_POSITIVO],
                                 help_text="Vacío = precio de lista")
    actualizado_el = models.DateTimeField(auto_now=True)

    class Meta:
        """Un precio por cliente y producto."""
        verbose_name = "precio por cliente"
        verbose_name_plural = "precios por cliente"
        constraints = [models.UniqueConstraint(fields=["cliente", "producto"], name="un_precio_por_cliente_y_producto")]

    def __str__(self):
        """Cliente, producto y precio."""
        return f"{self.cliente} - {self.producto.nombre}: {self.precio or 'lista'}"
