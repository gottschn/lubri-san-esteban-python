"""Formulario de compras."""
from django import forms

from ..models import Compra, Producto, Proveedor
from .base import BootstrapModelForm, FechaInput, validar_no_futura


class CompraForm(BootstrapModelForm):
    class Meta:
        model = Compra
        fields = ["proveedor", "fecha", "producto", "cantidad", "total"]
        widgets = {"fecha": FechaInput(), "cantidad": forms.NumberInput(attrs={"min": 1})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo proveedores y productos activos (los dados de baja no se eligen para compras nuevas).
        self.fields["proveedor"].queryset = Proveedor.objects.activos()
        self.fields["producto"].queryset = Producto.objects.activos().filter(stock_de__isnull=True)

    def clean_fecha(self):
        return validar_no_futura(self.cleaned_data["fecha"])
