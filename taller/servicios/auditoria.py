"""
Registro de auditoría: una línea por cada acción importante (quién, qué, cuándo, desde qué IP).
Uso desde cualquier vista:   auditar(self.request, "NUEVA_VENTA", "Venta #12 a Mema por $ 3.000")
"""
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from ..models import Auditoria

# Acciones conocidas (el campo acepta cualquier texto, pero conviene usar siempre estas).
ACCIONES = {
    "LOGIN": "Inicio de sesión", "LOGOUT": "Cierre de sesión", "LOGIN_FALLIDO": "Login fallido",
    "LOGIN_BLOQUEADO": "Login bloqueado",
    "ALTA": "Alta", "MODIFICACION": "Modificación", "BAJA": "Baja", "REACTIVACION": "Reactivación",
    "NUEVA_VENTA": "Nueva venta", "ANULAR_VENTA": "Anulación de venta", "LIMITE_SUPERADO": "Límite de crédito superado",
    "NUEVO_PAGO": "Pago registrado", "ANULAR_PAGO": "Anulación de pago",
    "NUEVA_COMPRA": "Nueva compra", "EDITAR_COMPRA": "Corrección de compra", "ANULAR_COMPRA": "Anulación de compra",
    "AJUSTE_STOCK": "Ajuste de stock",
    "USUARIO_ALTA": "Alta de usuario", "USUARIO_MODIFICACION": "Cambio de usuario",
    "USUARIO_BAJA": "Baja de usuario", "USUARIO_REACTIVACION": "Reactivación de usuario",
    "USUARIO_CLAVE": "Cambio de contraseña",
    "PRECIO_CLIENTE": "Precio especial", "EXPORTAR": "Exportación a Excel",
    "COPIA_SEGURIDAD": "Copia de seguridad",
    "RECORDATORIO": "Recordatorio de deuda",
}


def ip_de(request):
    """IP de quien hizo el pedido. Si algún día la app corre detrás de un proxy (Render, nginx),
    la IP real viene en X-Forwarded-For y habría que configurarlo; acá se usa la directa."""
    return request.META.get("REMOTE_ADDR") if request is not None else None


def auditar(request, accion, detalle="", usuario=None):
    """Guarda en la auditoría quién hizo qué, cuándo y desde qué IP."""
    usuario = usuario or (request.user if request is not None and request.user.is_authenticated else None)
    return Auditoria.objects.create(usuario=usuario, accion=accion, detalle=str(detalle)[:255], ip=ip_de(request))


@receiver(user_logged_in)
def al_entrar(sender, request, user, **kwargs):
    """Registra cada inicio de sesión."""
    auditar(request, "LOGIN", f"{user.username} inició sesión", usuario=user)


@receiver(user_logged_out)
def al_salir(sender, request, user, **kwargs):
    """Registra cada cierre de sesión."""
    if user is not None:
        auditar(request, "LOGOUT", f"{user.username} cerró sesión", usuario=user)


@receiver(user_login_failed)
def al_fallar(sender, credentials, request=None, **kwargs):
    """Registra cada intento de login fallido (sin la contraseña)."""
    # Nunca se guarda la contraseña probada: solo el usuario que se intentó usar.
    from .seguridad import detalle_fallido  # import acá para evitar una importación circular
    auditar(request, "LOGIN_FALLIDO", detalle_fallido(credentials.get("username", "")))
