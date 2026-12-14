"""Usuarios comunes (Dueño / Empleado). El ADMINISTRADOR no se crea desde acá: solo desde la base,
con `python manage.py createsuperuser`."""
from django import forms
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm
from django.contrib.auth.models import Group, User

from .base import BootstrapMixin

ROLES = ["Dueño", "Empleado"]


class RolMixin(forms.Form):
    """Agrega el campo Rol (Dueño o Empleado) a los formularios de usuario."""
    rol = forms.ModelChoiceField(queryset=Group.objects.filter(name__in=ROLES), empty_label=None,
                                 widget=forms.RadioSelect, help_text="Dueño: todo. Empleado: ventas, pagos y clientes.")

    def guardar_rol(self, usuario):
        """Asigna al usuario el rol elegido."""
        usuario.groups.set([self.cleaned_data["rol"]])


class UsuarioCrearForm(BootstrapMixin, RolMixin, UserCreationForm):
    """Alta de un usuario Dueño o Empleado (nunca administrador)."""
    class Meta(UserCreationForm.Meta):
        """Modelo y campos del formulario."""
        model = User
        fields = ["username", "first_name", "last_name", "email"]

    def save(self, commit=True):
        """Guarda el usuario sin permisos de administrador y le asigna el rol."""
        usuario = super().save(commit=False)
        usuario.is_staff = usuario.is_superuser = False  # nunca entra al /admin/ ni es administrador
        if commit:
            usuario.save()
            self.guardar_rol(usuario)
        return usuario


class UsuarioEditarForm(BootstrapMixin, RolMixin, forms.ModelForm):
    """Edición de los datos y el rol de un usuario."""
    class Meta:
        """Modelo y campos del formulario."""
        model = User
        fields = ["first_name", "last_name", "email"]

    def __init__(self, *args, **kwargs):
        """Muestra el rol actual del usuario."""
        super().__init__(*args, **kwargs)
        self.fields["rol"].initial = self.instance.groups.filter(name__in=ROLES).first()

    def save(self, commit=True):
        """Guarda los datos y el rol."""
        usuario = super().save(commit)
        if commit:
            self.guardar_rol(usuario)
        return usuario


class UsuarioClaveForm(BootstrapMixin, SetPasswordForm):
    """Cambio de contraseña de un usuario, hecho por el administrador."""
    pass
