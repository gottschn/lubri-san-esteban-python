"""Formularios de la venta: el encabezado y los renglones (formset)."""
from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from ..models import Cliente, Pago, Producto, Venta, VentaItem
from .base import BootstrapMixin, BootstrapModelForm, FechaInput, validar_no_futura


class VentaForm(BootstrapMixin, forms.Form):
    """Encabezado de la venta: a quién, cuándo y si se cobró en el momento."""
    cliente = forms.ModelChoiceField(queryset=Cliente.objects.activos())
    fecha = forms.DateField(label="Fecha de entrega", widget=FechaInput(), initial=timezone.localdate)
    cobrada = forms.BooleanField(label="Se cobró en el momento", required=False,
                                 help_text="Si no se tilda, queda como deuda del cliente.")
    medio = forms.ChoiceField(label="Medio de pago", choices=Pago.MEDIOS, initial=Pago.EFECTIVO, required=False)

    def clean_medio(self):
        """Si no se elige medio de pago, se toma efectivo."""
        return self.cleaned_data.get("medio") or Pago.EFECTIVO
    autorizar_exceso = forms.BooleanField(label="Autorizar aunque supere el límite de crédito", required=False)

    def clean_fecha(self):
        """La fecha de la venta no puede ser futura."""
        return validar_no_futura(self.cleaned_data["fecha"])


class VentaItemForm(BootstrapModelForm):
    """Un renglón de la venta: producto, cantidad y precio."""
    class Meta:
        """Modelo y campos del formulario."""
        model = VentaItem
        fields = ["producto", "cantidad", "precio_unitario"]
        widgets = {"cantidad": forms.NumberInput(attrs={"min": 1})}

    def __init__(self, *args, **kwargs):
        """Ofrece solo productos activos que se venden."""
        super().__init__(*args, **kwargs)
        self.fields["producto"].queryset = (Producto.objects.activos().filter(precio_venta__isnull=False)
                                            .select_related("stock_de"))
        # Si se deja vacío, se usa el precio de lista del producto (el modelo exige > 0).
        self.fields["precio_unitario"].required = False
        self.fields["precio_unitario"].widget.attrs.update(placeholder="Precio de lista", min="0.01", step="0.01")


class BaseVentaItemFormSet(BaseInlineFormSet):
    """Conjunto de renglones de una venta."""
    def clean(self):
        """Suma lo pedido por stock real (bc y ba descuentan del mismo bidón 5 L)
        y verifica que alcance. Es el aviso amable; la garantía final está en
        Producto.mover_stock(), que vuelve a controlar al momento de guardar."""
        super().clean()
        if any(self.errors):
            return
        pedidos = {}
        for form in self.forms:
            if form.cleaned_data and form.cleaned_data.get("producto"):
                origen = form.cleaned_data["producto"].producto_stock
                pedidos[origen] = pedidos.get(origen, 0) + form.cleaned_data.get("cantidad", 0)
        for origen, cant in pedidos.items():
            if cant > origen.stock:
                raise forms.ValidationError(
                    f"No hay stock suficiente de {origen.nombre}: pediste {cant}, quedan {origen.stock}.")


# Un formset = varios formularios de VentaItem juntos (los renglones de la venta).
VentaItemFormSet = inlineformset_factory(
    Venta, VentaItem, form=VentaItemForm, formset=BaseVentaItemFormSet,
    extra=2, min_num=1, validate_min=True, can_delete=False,
)
