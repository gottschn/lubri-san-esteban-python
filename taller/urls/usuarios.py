"""Rutas de usuarios: URL -> controlador (taller/views/usuarios.py)."""
from django.urls import path

from ..views import usuarios as v

# Solo el administrador. El administrador mismo se crea desde la base
# (python manage.py createsuperuser), nunca desde acá.
urlpatterns = [
    path("", v.UsuarioList.as_view(), name="usuario_list"),
    path("nuevo/", v.UsuarioCreate.as_view(), name="usuario_create"),
    path("<int:pk>/editar/", v.UsuarioUpdate.as_view(), name="usuario_update"),
    path("<int:pk>/clave/", v.UsuarioClave.as_view(), name="usuario_clave"),
    path("<int:pk>/baja/", v.UsuarioBaja.as_view(), name="usuario_baja"),
    path("<int:pk>/reactivar/", v.UsuarioReactivar.as_view(), name="usuario_reactivar"),
]
