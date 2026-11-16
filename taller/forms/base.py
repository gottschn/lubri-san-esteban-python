"""Piezas comunes de los formularios: estilos de Bootstrap, fechas, nombres únicos, motivo de baja o anulación."""
from django import forms
from django.utils import timezone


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


class AnulacionForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(label="Motivo de la anulación", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: se cargó por error"}))


class BajaForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(label="Motivo de la baja", max_length=200, min_length=5,
                             widget=forms.TextInput(attrs={"placeholder": "Ej.: cerró el local"}))
