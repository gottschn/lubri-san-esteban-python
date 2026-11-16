"""Proveedores (a quién se le compra)."""

from django.db import models

from .base import TELEFONO, BajaLogica


class Proveedor(BajaLogica):
    nombre = models.CharField(max_length=80, unique=True)
    telefono = models.CharField("Teléfono", max_length=30, blank=True, validators=[TELEFONO])
    observaciones = models.CharField(max_length=200, blank=True)

    class Meta(BajaLogica.Meta):
        abstract = False
        ordering = ["nombre"]
        verbose_name_plural = "proveedores"

    def __str__(self):
        return self.nombre
