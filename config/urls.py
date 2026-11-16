"""URLs raíz: login/logout, admin de Django y las URLs de la app taller."""
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.generic import TemplateView

from taller.servicios.seguridad import LoginSeguroForm

urlpatterns = [
    path("admin/", admin.site.urls),
    # Vistas de login/logout que ya trae Django (usan templates/registration/login.html)
    # El formulario de login bloquea un rato después de varios intentos fallidos (taller/seguridad.py).
    path("login/", auth_views.LoginView.as_view(authentication_form=LoginSeguroForm), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # PWA: la app se puede instalar en el celular (manifest + service worker en la raíz del sitio).
    path("manifest.webmanifest", TemplateView.as_view(template_name="pwa/manifest.webmanifest",
                                                      content_type="application/manifest+json"), name="manifest"),
    path("sw.js", TemplateView.as_view(template_name="pwa/sw.js", content_type="application/javascript"), name="sw"),
    path("sin-conexion/", TemplateView.as_view(template_name="taller/publico/sin_conexion.html"), name="offline"),
    path("", include("taller.urls")),
]
