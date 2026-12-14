"""Registro de auditoría: quién hizo qué, cuándo y desde dónde."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Auditoria(models.Model):
    """Registro de quién hizo qué, cuándo y desde dónde. Solo se agrega: no se edita ni se
    borra (en PostgreSQL el usuario de la app ni siquiera tiene UPDATE sobre esta tabla)."""
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                related_name="auditoria")
    accion = models.CharField("Acción", max_length=30, db_index=True)
    detalle = models.CharField(max_length=255, blank=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)

    class Meta:
        """Orden (lo más nuevo primero) y nombres."""
        ordering = ["-fecha", "-id"]
        verbose_name = "registro de auditoría"
        verbose_name_plural = "auditoría"
        default_permissions = ("view",)  # nadie puede agregar, cambiar ni borrar a mano

    def __str__(self):
        """Fecha, usuario y acción del registro."""
        return f"{timezone.localtime(self.fecha):%d/%m/%Y %H:%M} {self.usuario or '-'} {self.accion}"
