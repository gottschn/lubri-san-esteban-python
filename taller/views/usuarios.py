"""Usuarios: solo el ADMINISTRADOR. El administrador mismo se crea SOLO desde la base
(`python manage.py createsuperuser`); desde acá se gestionan los usuarios comunes (Dueño / Empleado).
Los usuarios no se borran: se desactivan (no pueden entrar, pero su historial queda)."""

from django.contrib import messages
from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib.auth.models import User
from django.contrib.auth.views import redirect_to_login
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, FormView, ListView, UpdateView

from ..forms import BajaForm, UsuarioClaveForm, UsuarioCrearForm, UsuarioEditarForm
from ..servicios.auditoria import auditar

# El ADMINISTRADOR (superusuario) se crea SOLO desde la base: `python manage.py createsuperuser`.
# Desde acá el administrador crea y gestiona los usuarios comunes (Dueño / Empleado).
# Los usuarios no se borran: se desactivan (no pueden entrar, pero su historial queda).

class SoloAdministrador(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_superuser

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return redirect_to_login(self.request.get_full_path())
        raise PermissionDenied


def usuarios_comunes():
    """Los administradores no se tocan desde la app (ni se editan, ni se desactivan)."""
    return User.objects.filter(is_superuser=False)


class UsuarioList(SoloAdministrador, ListView):
    model = User
    template_name = "taller/usuarios/lista.html"
    paginate_by = 15

    def get_queryset(self):
        qs = User.objects.prefetch_related("groups").order_by("-is_superuser", "username")
        qs = qs.filter(is_active=self.request.GET.get("bajas") != "1")
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(q=self.request.GET.get("q", ""), ver_bajas=self.request.GET.get("bajas") == "1",
                   con_bajas=True, puede_crear=True)
        return ctx


class UsuarioFormBase(SoloAdministrador, SuccessMessageMixin):
    template_name = "taller/comunes/form.html"
    success_url = reverse_lazy("usuario_list")
    titulo = ""

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(titulo=self.titulo, volver=self.success_url)
        return ctx


class UsuarioCreate(UsuarioFormBase, CreateView):
    form_class = UsuarioCrearForm
    titulo = "Nuevo usuario"
    success_message = "Usuario %(username)s creado."

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        auditar(self.request, "USUARIO_ALTA", f"{self.object.username} con rol {form.cleaned_data['rol']}")
        return respuesta


class UsuarioUpdate(UsuarioFormBase, UpdateView):
    form_class = UsuarioEditarForm
    success_message = "Usuario actualizado."

    def get_queryset(self):
        return usuarios_comunes()

    @property
    def titulo(self):
        return f"Editar usuario {self.object.username}"

    def form_valid(self, form):
        respuesta = super().form_valid(form)
        auditar(self.request, "USUARIO_MODIFICACION", f"{self.object.username}: rol {form.cleaned_data['rol']}")
        return respuesta


class UsuarioClave(UsuarioFormBase, FormView):
    form_class = UsuarioClaveForm
    success_message = "Contraseña cambiada."

    def dispatch(self, request, *args, **kwargs):
        self.usuario = get_object_or_404(usuarios_comunes(), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    @property
    def titulo(self):
        return f"Nueva contraseña para {self.usuario.username}"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.usuario
        return kwargs

    def form_valid(self, form):
        form.save()
        auditar(self.request, "USUARIO_CLAVE", f"Contraseña de {self.usuario.username}")
        return super().form_valid(form)


class UsuarioBaja(SoloAdministrador, FormView):
    form_class = BajaForm
    template_name = "taller/comunes/baja.html"
    success_url = reverse_lazy("usuario_list")

    def dispatch(self, request, *args, **kwargs):
        self.object = get_object_or_404(usuarios_comunes(), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(object=self.object, volver=self.success_url, tipo="usuario",
                   aviso="No va a poder iniciar sesión. Todo lo que registró queda en el historial.")
        return ctx

    def form_valid(self, form):
        if self.object.is_active:
            User.objects.filter(pk=self.object.pk).update(is_active=False)
            auditar(self.request, "USUARIO_BAJA", f"{self.object.username}: {form.cleaned_data['motivo']}")
            messages.success(self.request, f"Usuario {self.object.username} desactivado.")
        return redirect(self.success_url)


class UsuarioReactivar(SoloAdministrador, View):
    def post(self, request, pk):
        usuario = get_object_or_404(usuarios_comunes(), pk=pk)
        if not usuario.is_active:
            User.objects.filter(pk=usuario.pk).update(is_active=True)
            auditar(request, "USUARIO_REACTIVACION", usuario.username)
            messages.success(request, f"Usuario {usuario.username} reactivado.")
        return redirect("usuario_list")
