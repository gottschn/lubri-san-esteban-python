"""Piezas comunes a todos los modelos: validadores, la excepción de stock y la baja lógica."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

# Validadores reutilizables (Django los aplica en los formularios y en full_clean()).
PRECIO_POSITIVO = MinValueValidator(Decimal("0.01"), "El importe tiene que ser mayor a 0.")


TELEFONO = RegexValidator(r"^[0-9+()\-\s]*$", "Solo números, espacios, +, - y paréntesis.")


class StockInsuficiente(Exception):
    """Se lanza cuando se intenta sacar más stock del que hay. Al lanzarse dentro de
    transaction.atomic(), Django deshace todo lo que se había guardado."""

    def __init__(self, producto, pedido):
        """Guarda el producto y la cantidad pedida, y arma el mensaje."""
        self.producto, self.pedido = producto, pedido
        super().__init__(f"No hay stock suficiente de {producto.nombre}: "
                         f"se necesitan {pedido} y quedan {producto.stock}.")


class BajaLogicaQuerySet(models.QuerySet):
    """Consultas para modelos con baja lógica."""
    def activos(self):
        """Solo los registros activos."""
        return self.filter(activo=True)

    def dados_de_baja(self):
        """Solo los registros dados de baja."""
        return self.filter(activo=False)


class BajaLogica(models.Model):
    """Modelo ABSTRACTO (no crea tabla): agrega a otros modelos los campos de baja lógica.
    Dar de baja NO borra la fila: la marca como inactiva, con quién, cuándo y por qué.
    Así se conserva el historial (ventas viejas siguen mostrando a su cliente) y se puede
    reactivar. Nada del negocio se borra de la base."""
    activo = models.BooleanField(default=True, editable=False)
    fecha_baja = models.DateTimeField("Fecha de baja", null=True, blank=True, editable=False)
    baja_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 editable=False, related_name="+")
    motivo_baja = models.CharField("Motivo de la baja", max_length=200, blank=True, editable=False)

    objects = BajaLogicaQuerySet.as_manager()

    class Meta:
        """Modelo abstracto: no crea tabla propia."""
        abstract = True

    def dar_de_baja(self, usuario, motivo):
        """Marca el registro como inactivo, con fecha, usuario y motivo (no lo borra)."""
        self.activo, self.fecha_baja, self.baja_por, self.motivo_baja = False, timezone.now(), usuario, motivo
        self.save(update_fields=["activo", "fecha_baja", "baja_por", "motivo_baja"])

    def reactivar(self):
        """Vuelve a activar un registro dado de baja."""
        self.activo, self.fecha_baja, self.baja_por, self.motivo_baja = True, None, None, ""
        self.save(update_fields=["activo", "fecha_baja", "baja_por", "motivo_baja"])
