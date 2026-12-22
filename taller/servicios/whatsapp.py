"""
WhatsApp sin pagar ninguna API: se arma un link https://wa.me/<número>?text=<mensaje>.
Al tocarlo, se abre WhatsApp (en el celular o en WhatsApp Web) con el mensaje ya escrito,
y el que envía es la persona, desde su propio WhatsApp. El sistema no manda nada solo.

Además, cada cliente tiene un link de SOLO LECTURA a su estado de cuenta. El link va
firmado (django.core.signing): no se puede adivinar ni cambiar el número de cliente, y
vence a los ESTADO_CUENTA_DIAS días. No hace falta usuario para verlo.
"""
import re
from urllib.parse import quote

from django.conf import settings
from django.core import signing
from django.urls import reverse
from django.utils import timezone

from .formato import pesos

SALT = "estado-de-cuenta"


def dias_validez():
    """Días que dura el link del estado de cuenta."""
    return getattr(settings, "ESTADO_CUENTA_DIAS", 30)


def numero_whatsapp(telefono):
    """Pasa un teléfono argentino al formato internacional que pide WhatsApp.
    "11 2345-6789" -> "5491123456789". Conviene cargar los teléfonos con característica y sin
    el 0 ni el 15. Si viene con +54 se respeta. Si no hay teléfono, devuelve "" y WhatsApp
    deja elegir el contacto."""
    digitos = re.sub(r"\D", "", telefono or "")
    if not digitos:
        return ""
    if digitos.startswith("54"):
        return digitos
    return "549" + digitos.lstrip("0")


def link(texto, telefono=""):
    """Arma el link wa.me con el mensaje para el teléfono dado."""
    return f"https://wa.me/{numero_whatsapp(telefono)}?text={quote(texto)}"


# ---------- Link de solo lectura para el cliente ----------

def token_cliente(cliente):
    """Firma el número de cliente para el link público."""
    return signing.dumps(cliente.pk, salt=SALT)


def cliente_de_token(token):
    """Devuelve el id del cliente, o None si el link fue alterado o venció."""
    try:
        return signing.loads(token, salt=SALT, max_age=dias_validez() * 24 * 3600)
    except signing.BadSignature:  # incluye SignatureExpired
        return None


def url_estado(request, cliente):
    """Arma la dirección completa del estado de cuenta público del cliente."""
    return request.build_absolute_uri(reverse("estado_publico", args=[token_cliente(cliente)]))


# ---------- Mensajes ----------

def detalle_items(venta):
    """Texto corto con los productos de una venta."""
    return ", ".join(f"{i.cantidad} {i.producto.codigo or i.producto.nombre}" for i in venta.items.all())


def texto_cuenta(cliente, cuenta, ventas, url=""):
    """Mensaje con el estado de cuenta. `ventas` ya viene con el estado calculado (con_estado)."""
    hoy = timezone.localdate()
    lineas = [f"Hola {cliente.nombre}! Te paso el estado de tu cuenta en San Esteban al {hoy:%d/%m/%Y}."]
    pendientes = [v for v in ventas if not v.anulada and v.saldo > 0]
    if pendientes:
        lineas.append("")
        lineas.append("Entregas pendientes:")
        for v in sorted(pendientes, key=lambda v: v.fecha):
            extra = f" (pagaste {pesos(v.pagado)})" if v.pagado else ""
            lineas.append(f"• {timezone.localtime(v.fecha):%d/%m}: {detalle_items(v)} — debe {pesos(v.saldo)}{extra}")
        lineas.append("")
        lineas.append(f"Total a pagar: {pesos(cuenta.deuda)}")
    elif cuenta.a_favor:
        lineas.append(f"Tenés {pesos(cuenta.a_favor)} a favor para tus próximas compras.")
    else:
        lineas.append("Estás al día, no debés nada.")
    if url:
        lineas += ["", f"Detalle: {url}"]
    lineas += ["", "¡Gracias!"]
    return "\n".join(lineas)


def texto_remito(venta):
    """Mensaje con el remito. `venta` ya viene con el estado calculado (con_estado)."""
    lineas = [f"San Esteban · Remito #{venta.pk} del {timezone.localtime(venta.fecha):%d/%m/%Y}", ""]
    for i in venta.items.all():
        lineas.append(f"{i.cantidad} x {i.producto.nombre} a {pesos(i.precio_unitario)} = {pesos(i.subtotal)}")
    lineas += ["", f"Total: {pesos(venta.total)}"]
    if venta.anulada:
        lineas.append("Estado: ANULADA")
    elif venta.saldo > 0:
        lineas.append(f"Estado: {venta.estado_texto} (debe {pesos(venta.saldo)})")
    else:
        lineas.append("Estado: Pagada. ¡Gracias!")
    return "\n".join(lineas)


def texto_recordatorio(cliente, deuda, desde, url=""):
    """Mensaje corto y amable para recordarle a un cliente lo que debe."""
    lineas = [f"Hola {cliente.nombre}! ¿Cómo andás? Te escribo de San Esteban para recordarte que tenés "
              f"un saldo pendiente de {pesos(deuda)}"
              + (f", con entregas desde el {desde:%d/%m/%Y}." if desde else ".")]
    if url:
        lineas += ["", f"Acá podés ver el detalle: {url}"]
    lineas += ["", "Cuando puedas, avisame cómo querés pagarlo. ¡Gracias!"]
    return "\n".join(lineas)
