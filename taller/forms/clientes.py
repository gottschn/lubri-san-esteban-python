"""Formulario de clientes."""
from django import forms

from ..models import Cliente
from .base import BootstrapModelForm, NombreUnicoMixin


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
