"""
Formularios: Django los arma solo a partir del modelo (ModelForm),
incluida la validación (campos obligatorios, nombres únicos, importes > 0, etc.).
Acá sumamos las validaciones propias del negocio.
"""
from django import forms
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm
from django.contrib.auth.models import Group, User
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.utils import timezone

from .models import Cliente, Compra, Pago, Producto, Proveedor, Venta, VentaItem


class BootstrapMixin:
    """Agrega las clases CSS de Bootstrap a todos los campos, así no lo repetimos."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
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
        fields = ["nombre", "tipo", "telefono", "direccion", "email", "limite_credito"]
        widgets = {"limite_credito": forms.NumberInput(attrs={"min": 0, "step": "0.01"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "limite_credito" in self.fields:
            self.fields["limite_credito"].required = False  # vacío = 0 = sin límite

    def clean_limite_credito(self):
        return self.cleaned_data.get("limite_credito") or 0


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
    medio = forms.ChoiceField(label="Medio de pago", choices=Pago.MEDIOS, initial=Pago.EFECTIVO, required=False)

    def clean_medio(self):
        return self.cleaned_data.get("medio") or Pago.EFECTIVO
    autorizar_exceso = forms.BooleanField(label="Autorizar aunque supere el límite de crédito", required=False)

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


class AnulacionForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(label="Motivo de la anulación", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: se cargó por error"}))


class BajaForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(label="Motivo de la baja", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: cerró el local"}))


# ---------- Usuarios ----------
# El ADMINISTRADOR (superusuario) no se crea desde acá: solo desde la base, con
# `python manage.py createsuperuser`. Estos formularios crean usuarios comunes con un rol.

ROLES = ["Dueño", "Empleado"]


class RolMixin(forms.Form):
    rol = forms.ModelChoiceField(queryset=Group.objects.filter(name__in=ROLES), empty_label=None,
                                 widget=forms.RadioSelect, help_text="Dueño: todo. Empleado: ventas, pagos y clientes.")

    def guardar_rol(self, usuario):
        usuario.groups.set([self.cleaned_data["rol"]])


class UsuarioCrearForm(BootstrapMixin, RolMixin, UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ["username", "first_name", "last_name", "email"]

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.is_staff = usuario.is_superuser = False  # nunca entra al /admin/ ni es administrador
        if commit:
            usuario.save()
            self.guardar_rol(usuario)
        return usuario


class UsuarioEditarForm(BootstrapMixin, RolMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rol"].initial = self.instance.groups.filter(name__in=ROLES).first()

    def save(self, commit=True):
        usuario = super().save(commit)
        if commit:
            self.guardar_rol(usuario)
        return usuario


class UsuarioClaveForm(BootstrapMixin, SetPasswordForm):
    pass
