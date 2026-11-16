"""Usuarios comunes (Dueño / Empleado). El ADMINISTRADOR no se crea desde acá: solo desde la base,
con `python manage.py createsuperuser`."""
from django import forms
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm
from django.contrib.auth.models import Group, User

from .base import BootstrapMixin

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
