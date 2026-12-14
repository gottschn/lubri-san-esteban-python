"""URLs raíz: login/logout, admin de Django y las URLs de la app taller."""
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.staticfiles.views import serve
from django.http import HttpResponse
from django.urls import include, path, re_path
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
    # El programa de escritorio pregunta acá si ya hay uno abierto (no muestra ningún dato).
    path("salud/", lambda request: HttpResponse("san-esteban ok", content_type="text/plain"), name="salud"),
    path("", include("taller.urls")),
]

# Programa de escritorio: no hay nginx ni otro servidor web adelante, así que Django mismo
# entrega el CSS, las fuentes y los íconos (con DEBUG=1 ya lo hace runserver).
if settings.ESCRITORIO and not settings.DEBUG:
    urlpatterns.insert(0, re_path(r"^static/(?P<path>.*)$", serve, {"insecure": True}))
