"""Pagos de los clientes: pueden ser parciales o cubrir varias ventas."""

from django.conf import settings
from django.db import models
from django.utils import timezone

from .base import PRECIO_POSITIVO
from .clientes import Cliente
from .ventas import Venta


class Pago(models.Model):
    """Plata que entrega un cliente. Puede cubrir una venta entera, una parte, o varias.
    Cómo se reparte entre sus ventas se CALCULA (primero la venta indicada, si hay; el resto,
    de la más vieja a la más nueva), así nunca queda un saldo guardado que no coincida.
    Lo que sobra queda a favor del cliente. Un pago no se borra: se anula."""
    EFECTIVO, TRANSFERENCIA, OTRO = "EFECTIVO", "TRANSFERENCIA", "OTRO"
    MEDIOS = [(EFECTIVO, "Efectivo"), (TRANSFERENCIA, "Transferencia"), (OTRO, "Otro")]

    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="pagos")
    fecha = models.DateField(default=timezone.localdate)
    monto = models.DecimalField(max_digits=12, decimal_places=2, validators=[PRECIO_POSITIVO])
    medio = models.CharField("Medio de pago", max_length=15, choices=MEDIOS, default=EFECTIVO)
    venta = models.ForeignKey(Venta, on_delete=models.PROTECT, null=True, blank=True, related_name="pagos",
                              verbose_name="Aplicar primero a",
                              help_text="Opcional. Si no se elige, cubre las ventas más viejas.")
    observacion = models.CharField("Observación", max_length=200, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                       blank=True, editable=False, related_name="pagos_registrados")
    registrado_el = models.DateTimeField(default=timezone.now, editable=False)
    anulada_el = models.DateTimeField("Anulado el", null=True, blank=True, editable=False)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, editable=False, related_name="pagos_anulados")
    motivo_anulacion = models.CharField("Motivo de la anulación", max_length=200, blank=True, editable=False)

    class Meta:
        """Orden: los más nuevos primero."""
        ordering = ["-fecha", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(monto__gt=0), name="pago_monto_positivo")]

    @property
    def anulada(self):
        """True si el pago está anulado."""
        return self.anulada_el is not None

    def __str__(self):
        """Cliente, fecha y monto."""
        return f"Pago de {self.cliente} - {self.fecha:%d/%m/%Y} - $ {self.monto}"
