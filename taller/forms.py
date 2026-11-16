"""
Formularios: Django los arma solo a partir del modelo (ModelForm),
incluida la validación (campos obligatorios, nombres únicos, importes > 0, etc.).
Acá sumamos las validaciones propias del negocio.
"""
from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from .models import Cliente, Compra, Producto, Proveedor, Venta, VentaItem


class BootstrapMixin:
    """Agrega las clases CSS de Bootstrap a todos los campos, así no lo repetimos."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs["class"] = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                widget.attrs["class"] = "form-select"
            else:
                widget.attrs["class"] = "form-control"


class BootstrapModelForm(BootstrapMixin, forms.ModelForm):
    pass


class FechaInput(forms.DateInput):
    """Selector de fecha del navegador (formato que entiende <input type=date>)."""
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


def validar_no_futura(fecha):
    if fecha and fecha > timezone.localdate():
        raise forms.ValidationError("La fecha no puede ser posterior a hoy.")
    return fecha


class NombreUnicoMixin:
    """unique=True distingue mayúsculas ("Colón" y "colón" serían dos clientes).
    Esto lo evita comparando sin importar mayúsculas (iexact)."""

    def clean_nombre(self):
        nombre = self.cleaned_data["nombre"]
        repetido = self._meta.model.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk).first()
        if repetido and not repetido.activo:
            # Está dado de baja (sigue en la base): mejor reactivarlo que crear otro igual.
            raise forms.ValidationError(f"Ya existe \"{repetido.nombre}\", dado de baja. "
                                        f"Reactivalo desde \"Ver dados de baja\".")
        if repetido:
            raise forms.ValidationError(f"Ya existe \"{repetido.nombre}\".")
        return nombre


class ClienteForm(NombreUnicoMixin, BootstrapModelForm):
    class Meta:
        model = Cliente
        fields = ["nombre", "tipo", "telefono", "direccion", "email"]


class ProveedorForm(NombreUnicoMixin, BootstrapModelForm):
    class Meta:
        model = Proveedor
        fields = ["nombre", "telefono", "observaciones"]


class ProductoForm(NombreUnicoMixin, BootstrapModelForm):
    class Meta:
        model = Producto
        fields = ["nombre", "codigo", "capacidad", "precio_venta", "stock", "stock_minimo", "stock_de"]
        widgets = {"stock": forms.NumberInput(attrs={"min": 0})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo se puede depender de un producto activo con stock propio (y no de sí mismo).
        qs = Producto.objects.activos().filter(stock_de__isnull=True)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        self.fields["stock_de"].queryset = qs
        self.fields["stock_de"].empty_label = "Stock propio"

    def clean(self):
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


# ---------- Ventas ----------

class VentaForm(BootstrapMixin, forms.Form):
    """Encabezado de la venta: a quién, cuándo y si se cobró en el momento."""
    cliente = forms.ModelChoiceField(queryset=Cliente.objects.activos())
    fecha = forms.DateField(label="Fecha de entrega", widget=FechaInput(), initial=timezone.localdate)
    cobrada = forms.BooleanField(label="Se cobró en el momento", required=False,
                                 help_text="Si no se tilda, queda como deuda del cliente.")

    def clean_fecha(self):
        return validar_no_futura(self.cleaned_data["fecha"])


class VentaItemForm(BootstrapModelForm):
    class Meta:
        model = VentaItem
        fields = ["producto", "cantidad", "precio_unitario"]
        widgets = {"cantidad": forms.NumberInput(attrs={"min": 1})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["producto"].queryset = (Producto.objects.activos().filter(precio_venta__isnull=False)
                                            .select_related("stock_de"))
        # Si se deja vacío, se usa el precio de lista del producto (el modelo exige > 0).
        self.fields["precio_unitario"].required = False
        self.fields["precio_unitario"].widget.attrs.update(placeholder="Precio de lista", min="0.01", step="0.01")


class BaseVentaItemFormSet(BaseInlineFormSet):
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


class CobroForm(BootstrapMixin, forms.Form):
    fecha_pago = forms.DateField(label="Fecha de cobro", widget=FechaInput(), initial=timezone.localdate)

    def __init__(self, *args, venta, **kwargs):
        self.venta = venta
        super().__init__(*args, **kwargs)

    def clean_fecha_pago(self):
        fecha = validar_no_futura(self.cleaned_data["fecha_pago"])
        entrega = timezone.localtime(self.venta.fecha).date()
        if fecha < entrega:
            raise forms.ValidationError(f"No puede ser anterior a la entrega ({entrega:%d/%m/%Y}).")
        return fecha


class AnulacionForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(label="Motivo de la anulación", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: se cargó por error"}))


class BajaForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(label="Motivo de la baja", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: cerró el local"}))
