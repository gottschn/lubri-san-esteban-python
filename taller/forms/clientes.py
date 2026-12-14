"""Formulario de clientes."""
from django import forms

from ..models import Cliente
from .base import BootstrapModelForm, NombreUnicoMixin


class ClienteForm(NombreUnicoMixin, BootstrapModelForm):
    """Alta y edición de clientes."""
    class Meta:
        """Modelo y campos del formulario."""
        model = Cliente
        fields = ["nombre", "tipo", "telefono", "direccion", "email", "limite_credito"]
        widgets = {"limite_credito": forms.NumberInput(attrs={"min": 0, "step": "0.01"})}

    def __init__(self, *args, **kwargs):
        """Prepara el campo del límite de crédito."""
        super().__init__(*args, **kwargs)
        if "limite_credito" in self.fields:
            self.fields["limite_credito"].required = False  # vacío = 0 = sin límite

    def clean_limite_credito(self):
        """Un límite vacío se guarda como 0 (sin límite)."""
        return self.cleaned_data.get("limite_credito") or 0
