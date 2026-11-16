"""Formulario de pagos."""
from django import forms
from django.utils import timezone

from ..models import Cliente, Pago, Venta
from .base import BootstrapModelForm, FechaInput, validar_no_futura


class PagoForm(BootstrapModelForm):
    """Pago de un cliente. Si viene desde una venta ("Cobrar"), se aplica primero a esa venta."""

    class Meta:
        model = Pago
        fields = ["cliente", "fecha", "monto", "medio", "venta", "observacion"]
        widgets = {"fecha": FechaInput(), "venta": forms.HiddenInput(),
                   "monto": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cliente"].queryset = Cliente.objects.activos()
        self.fields["venta"].queryset = Venta.objects.filter(anulada_el__isnull=True)

    def clean_fecha(self):
        return validar_no_futura(self.cleaned_data["fecha"])

    def clean(self):
        datos = super().clean()
        venta, cliente, fecha = datos.get("venta"), datos.get("cliente"), datos.get("fecha")
        if venta and cliente and venta.cliente_id != cliente.pk:
            self.add_error("cliente", f"La venta #{venta.pk} es de {venta.cliente}, no de {cliente}.")
        if venta and fecha:
            entrega = timezone.localtime(venta.fecha).date()
            if fecha < entrega:
                self.add_error("fecha", f"No puede ser anterior a la entrega ({entrega:%d/%m/%Y}).")
        return datos
