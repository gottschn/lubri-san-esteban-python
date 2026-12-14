"""Formulario de productos."""
from django import forms

from ..models import Producto
from .base import BootstrapModelForm, NombreUnicoMixin


class ProductoForm(NombreUnicoMixin, BootstrapModelForm):
    """Alta y edición de productos."""
    class Meta:
        """Modelo y campos del formulario."""
        model = Producto
        fields = ["nombre", "codigo", "capacidad", "precio_venta", "stock", "stock_minimo", "stock_de"]
        widgets = {"stock": forms.NumberInput(attrs={"min": 0})}

    def __init__(self, *args, **kwargs):
        """Ofrece como 'stock de' solo productos activos con stock propio."""
        super().__init__(*args, **kwargs)
        # Solo se puede depender de un producto activo con stock propio (y no de sí mismo).
        qs = Producto.objects.activos().filter(stock_de__isnull=True)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        self.fields["stock_de"].queryset = qs
        self.fields["stock_de"].empty_label = "Stock propio"

    def clean(self):
        """Valida la relación entre el producto y el producto del que toma el stock."""
        datos = super().clean()
        stock_de = datos.get("stock_de")
        p = self.instance
        if stock_de:
            if p.pk and p.variantes.exists():
                self.add_error("stock_de", "Otros productos toman el stock de este: no puede depender de otro.")
            stock_guardado = Producto.objects.get(pk=p.pk).stock if p.pk else 0
            if datos.get("stock") or stock_guardado:
                # Antes se ponía en 0 sin avisar y se perdían esas unidades.
                self.add_error("stock", "Un producto que toma el stock de otro no lleva stock propio: primero "
                                        "dejalo en 0 y guardá (queda como ajuste), después cambiá esto.")
        # Cambiar de dónde descuenta un producto que ya tuvo movimientos desarma el historial:
        # al anular una venta vieja, el stock volvería a otro lado.
        if p.pk and stock_de != p.stock_de and (p.vendidos.exists() or p.compras.exists()):
            self.add_error("stock_de", "No se puede cambiar: el producto ya tiene compras o ventas.")
        return datos
