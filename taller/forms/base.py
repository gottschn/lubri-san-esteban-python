"""Piezas comunes de los formularios: estilos de Bootstrap, fechas, nombres únicos, motivo de baja o anulación."""
from django import forms
from django.utils import timezone


class BootstrapMixin:
    """Agrega las clases CSS de Bootstrap a todos los campos, así no lo repetimos."""

    def __init__(self, *args, **kwargs):
        """Agrega a cada campo las clases de Bootstrap."""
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
    """Formulario de modelo con estilos de Bootstrap."""
    pass


class FechaInput(forms.DateInput):
    """Selector de fecha del navegador (formato que entiende <input type=date>)."""
    input_type = "date"

    def __init__(self, **kwargs):
        """Campo de fecha con el formato que entiende el navegador."""
        super().__init__(format="%Y-%m-%d", **kwargs)


def validar_no_futura(fecha):
    """Devuelve la fecha si no es futura; si lo es, lanza un error de validación."""
    if fecha and fecha > timezone.localdate():
        raise forms.ValidationError("La fecha no puede ser posterior a hoy.")
    return fecha


class NombreUnicoMixin:
    """unique=True distingue mayúsculas ("Colón" y "colón" serían dos clientes).
    Esto lo evita comparando sin importar mayúsculas (iexact)."""

    def clean_nombre(self):
        """Valida que el nombre no exista ya, sin importar mayúsculas (incluye dados de baja)."""
        nombre = self.cleaned_data["nombre"]
        repetido = self._meta.model.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk).first()
        if repetido and not repetido.activo:
            # Está dado de baja (sigue en la base): mejor reactivarlo que crear otro igual.
            raise forms.ValidationError(f"Ya existe \"{repetido.nombre}\", dado de baja. "
                                        f"Reactivalo desde \"Ver dados de baja\".")
        if repetido:
            raise forms.ValidationError(f"Ya existe \"{repetido.nombre}\".")
        return nombre


class AnulacionForm(BootstrapMixin, forms.Form):
    """Pide el motivo para anular una venta, compra o pago."""
    motivo = forms.CharField(label="Motivo de la anulación", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: se cargó por error"}))


class BajaForm(BootstrapMixin, forms.Form):
    """Pide el motivo para dar de baja un registro."""
    motivo = forms.CharField(label="Motivo de la baja", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: cerró el local"}))
