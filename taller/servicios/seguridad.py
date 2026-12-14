"""
Seguridad del login: después de varios intentos fallidos seguidos, ese usuario queda bloqueado
un rato DESDE ESA IP (así alguien que prueba contraseñas no puede seguir, pero tampoco puede
dejar a tu papá afuera desde otra conexión).

No hace falta una tabla nueva: los intentos fallidos ya quedan en la auditoría (LOGIN_FALLIDO).
Los valores se pueden cambiar en el .env: LOGIN_INTENTOS_MAX y LOGIN_BLOQUEO_MINUTOS.
"""
import os
from datetime import timedelta

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils import timezone

from ..models import Auditoria
from .auditoria import auditar, ip_de

INTENTOS_MAX = int(os.environ.get("LOGIN_INTENTOS_MAX", "5"))
BLOQUEO_MINUTOS = int(os.environ.get("LOGIN_BLOQUEO_MINUTOS", "15"))


def detalle_fallido(username):
    """Texto con el que la auditoría guarda un intento fallido (nunca la contraseña)."""
    return f'Intento fallido con el usuario "{username}"'


def intentos_recientes(username, ip):
    """Cuenta los logins fallidos recientes de un usuario desde una IP."""
    desde = timezone.now() - timedelta(minutes=BLOQUEO_MINUTOS)
    return Auditoria.objects.filter(accion="LOGIN_FALLIDO", ip=ip, detalle=detalle_fallido(username),
                                    fecha__gte=desde).count()


class LoginSeguroForm(AuthenticationForm):
    """Login que bloquea al usuario después de varios intentos fallidos."""
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Usuario o contraseña incorrectos.",
        "bloqueado": f"Demasiados intentos fallidos. Esperá {BLOQUEO_MINUTOS} minutos y volvé a probar.",
    }

    def clean(self):
        """Rechaza el login si el usuario está bloqueado."""
        username = (self.cleaned_data.get("username") or "").strip()
        if username and intentos_recientes(username, ip_de(self.request)) >= INTENTOS_MAX:
            auditar(self.request, "LOGIN_BLOQUEADO", f'Login bloqueado para "{username}"')
            raise forms.ValidationError(self.error_messages["bloqueado"], code="bloqueado")
        return super().clean()
